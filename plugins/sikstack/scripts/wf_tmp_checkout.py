"""A branch's checkout that moves nobody's (P144): the worktree already holding the branch, else a temporary `git worktree
add` under a fresh `mktemp -d` folder, removed on the way out, failure or not. `pr base-in` and the close's landing
(wf_land) run in it, and the `pr_stack=` steps `next` prints name the same kind of worktree; none of them ever switches
the working checkout off its branch."""
from __future__ import annotations

import contextlib
import hashlib
import re
import shlex
import shutil
import tempfile
from pathlib import Path

from wf_stamp import engine_mutation
from wf_gitio import _git, _worktree_entries

PREFIX = "sikstack-checkout-"  # the mktemp -d folder a temporary worktree sits in


def temporary(where: Path) -> bool:
    """True when `where` is a temporary worktree `checkout` added."""
    return Path(where).parent.name.startswith(PREFIX)


def holder(path, branch: str):
    """The worktree holding `branch` checked out in the repo at `path` (`git worktree list`), else None. A listed
    worktree whose folder is gone (a temporary one the OS cleared) holds nothing: it is pruned, so git lets the branch
    out again."""
    try:
        entries = _worktree_entries(cwd=path)
    except (SystemExit, OSError):
        return None
    where = next((Path(p) for p, ref in entries if ref == f"refs/heads/{branch}"), None)
    if where is not None and not where.is_dir():
        _git(["worktree", "prune"], cwd=path, check=False)
        return None
    return where


def step_path(path, branch: str) -> Path:
    """The temporary worktree the printed `pr_stack=` steps add for `branch` of the repo at `path` when no worktree
    holds it: one fixed name per repo and branch in the OS temp folder, outside every repo. Nothing is made here (`next`
    writes nothing); `git worktree add` refuses a folder there that is not empty."""
    key = hashlib.sha1(f"{Path(path).resolve()}\0{branch}".encode("utf-8")).hexdigest()[:8]
    return Path(tempfile.gettempdir()) / f"sikstack-stack-{re.sub(r'[^A-Za-z0-9._-]+', '-', branch)[:40]}-{key}"


def _drop(path, wt: Path, tmp: Path) -> None:
    """Remove the temporary worktree (whatever it holds: an aborted merge, stray files), its registration and folder."""
    engine_mutation()
    _git(["worktree", "remove", "--force", str(wt)], cwd=path, check=False)
    _git(["worktree", "prune"], cwd=path, check=False)
    shutil.rmtree(tmp, ignore_errors=True)


@contextlib.contextmanager
def checkout(path, branch: str, fail=SystemExit):
    """Yield the worktree to run `branch`'s work in: the one holding it (`holder`), else a temporary one added under a
    `mktemp -d` folder and removed when the block ends, also when it raises. A refused add (git's own reason: say, the
    branch checked out meanwhile) raises `fail(why)` with nothing left behind. An exception carrying a `.do` fix (a
    LandStop) leaving a temporary worktree is told that the worktree is gone and how to get one of the branch."""
    where = holder(path, branch)
    if where is not None:
        yield where
        return
    engine_mutation()
    tmp = Path(tempfile.mkdtemp(prefix=PREFIX))
    wt = tmp / re.sub(r"[^A-Za-z0-9._-]+", "-", branch)[:60]
    added = _git(["worktree", "add", "--quiet", str(wt), branch], cwd=path, check=False)
    if added.returncode != 0:
        _drop(path, wt, tmp)
        raise fail(f"git worktree add {wt} {branch} failed: {(added.stderr or added.stdout).strip() or added.returncode}")
    try:
        yield wt
    except BaseException as exc:
        if isinstance(getattr(exc, "do", None), str):
            exc.do += (f" ({wt} was a temporary worktree of {branch}, removed: to work on {branch} by hand, git -C "
                       f"{shlex.quote(str(path))} worktree add <a folder> {shlex.quote(branch)})")
        raise
    finally:
        _drop(path, wt, tmp)
