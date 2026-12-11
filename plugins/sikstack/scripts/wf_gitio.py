"""`_git` (the workspace's git runner, whose mutations cross the engine guard) and the git readers: `_ls_tree`,
`_rev_parse`, refs, the worktree list."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from wf_store import ROOT
from wf_model import WORKTREES_DIR
from wf_stamp import engine_mutation
from wf_ids import id_sort_key
import wf_stamp  # its _ENGINE: rebound at run time, read here as wf_stamp.<name>


GIT_MUTATING = frozenset({"add", "am", "apply", "checkout", "cherry-pick", "clean", "commit", "gc", "init", "merge",
                          "mv", "notes", "pull", "rebase", "reset", "restore", "revert", "rm", "stash", "switch", "tag",
                          "update-ref"})
GIT_WORKTREE_MUTATING = frozenset({"add", "lock", "move", "prune", "remove", "repair", "unlock"})
GIT_BRANCH_MUTATING = frozenset({"-d", "-D", "--delete", "-m", "-M", "--move", "-c", "-C", "--copy", "-f", "--force"})


def git_mutates(cmd: list) -> bool:
    """True for a git command that changes the repository (the engine stamp guards those in the workspace's repo)."""
    words = [str(w) for w in cmd]
    if not words:
        return False
    if words[0] == "worktree":
        return len(words) > 1 and words[1] in GIT_WORKTREE_MUTATING
    if words[0] == "branch":
        return bool(GIT_BRANCH_MUTATING & set(words[1:])) or (len(words) > 1 and not words[1].startswith("-"))
    return words[0] in GIT_MUTATING


def _git(cmd: list, cwd=None, check: bool = True):
    """Run a git command in the workspace root. With `check`, a failure raises SystemExit
    carrying git's own message, so every parallel-mode guard fails loudly and in one style. A command that changes
    a repo (git_mutates: the workspace's own, or a product repo's branch or worktree, always part of a workspace
    change) crosses the engine stamp's guard first, so an older engine than the stamp leaves no half-made branch."""
    if wf_stamp._ENGINE is not None and git_mutates(cmd):
        engine_mutation()
    try:
        proc = subprocess.run(["git", *cmd], cwd=str(cwd or ROOT), capture_output=True, text=True)
    except FileNotFoundError:
        raise SystemExit("git is not available; parallel execution needs git")
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        raise SystemExit(f"git {' '.join(cmd)} failed: {detail}")
    return proc


def _require_git_repo() -> None:
    proc = _git(["rev-parse", "--is-inside-work-tree"], check=False)
    if proc.returncode != 0 or proc.stdout.strip() != "true":
        raise SystemExit("not inside a git work tree; parallel execution needs a git repo")


def _branch_exists(branch: str) -> bool:
    return _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], check=False).returncode == 0


def _git_available(cwd=None) -> bool:
    """True when this workspace (or `cwd`: a nested install's host) sits inside a usable git work
    tree. Never raises: a workspace without git (or outside a repo) must keep working exactly as before."""
    try:
        proc = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=str(cwd or ROOT), capture_output=True, text=True)
    except Exception:  # noqa: BLE001 - git is optional
        return False
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def _git_dir(common: bool = False, cwd=None) -> Path:
    """This checkout's git dir (per-worktree state: HEAD, index, MERGE_HEAD, rebase-*) or, with
    `common`, the dir every worktree shares (refs, info/exclude). Absolute either way: git prints
    `.git` relative to the cwd in the main checkout and an absolute path from a linked worktree,
    and joining onto the cwd (ROOT, or `cwd`: a nested install's host) is right in both cases."""
    flag = "--git-common-dir" if common else "--git-dir"
    base = Path(cwd) if cwd is not None else ROOT
    return (base / _git(["rev-parse", flag], cwd=cwd).stdout.strip()).resolve()


def _git_operation_in_progress(cwd=None):
    """'merge' / 'rebase' while this checkout is mid-operation, else None. `git commit -- <paths>`
    refuses a partial commit during either, so the stamp commit needs a plain HEAD. With `cwd` (a
    nested install's host, P35) a cherry-pick or a bisect counts too: the host is never touched
    mid-operation, and its branch and worktree are cut only from a plain HEAD."""
    gd = _git_dir(cwd=cwd)
    if (gd / "MERGE_HEAD").exists():
        return "merge"
    if (gd / "rebase-merge").exists() or (gd / "rebase-apply").exists():
        return "rebase"
    if cwd is not None:
        if (gd / "CHERRY_PICK_HEAD").exists():
            return "cherry-pick"
        if (gd / "BISECT_LOG").exists():
            return "bisect"
    return None


def _ensure_worktrees_excluded(cwd=None) -> None:
    """Put `.claude/worktrees/` in the common `info/exclude` once, so a nested phase worktree never
    shows as untracked (or gets swept into `git add -A` as an embedded repo) in any checkout of this
    repo. Never `.gitignore`: that file is the adopter's, tracked, and theirs to edit.

    With `cwd` (a nested install's host, P35) the line goes into the HOST's common exclude, anchored
    as `/.claude/worktrees/` like the installer's managed block, and either form counts as present."""
    exclude = _git_dir(common=True, cwd=cwd) / "info" / "exclude"
    line = f"{WORKTREES_DIR}/" if cwd is None else f"/{WORKTREES_DIR}/"
    present = {line} if cwd is None else {line, f"{WORKTREES_DIR}/"}
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if present & {l.strip() for l in existing.splitlines()}:
        return
    sep = "" if not existing or existing.endswith("\n") else "\n"
    engine_mutation()
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text(f"{existing}{sep}# agentic workspace: per-phase git worktrees cut by worktree start\n{line}\n", encoding="utf-8")


_REPO_PREFIX = None


def _repo_prefix() -> str:
    """The workspace root's path inside the git repo ('' at the repo root).

    `git show <ref>:<path>` and `git cat-file <ref>:<path>` read the path from the tree's root, so every
    cross-ref read below prefixes the workspace-relative path with this. `git ls-tree` reads its path
    relative to the working directory (the workspace root, where `_git` runs), so a prefixed path goes
    only through `_ls_tree`, which reads from the repo's top. A pathspec (`git log/diff/status -- <path>`)
    is working-directory-relative too: give it the workspace-relative path, never a prefixed one."""
    global _REPO_PREFIX
    if _REPO_PREFIX is None:
        _REPO_PREFIX = _git(["rev-parse", "--show-prefix"], check=False).stdout.strip()
    return _REPO_PREFIX


def _ls_tree(ref: str, rel: str):
    """`git ls-tree --name-only` of the workspace-relative folder `rel` (ending in `/`) at `ref`, read from the
    repo's top: `--full-tree` makes git take the prefixed path from the top, not from the working directory,
    so a workspace installed in a subfolder of its repo lists its own folder, not `<prefix><prefix><rel>`
    (P66 F9). The printed names are full repo paths (`--full-tree` implies `--full-name`); at the repo root,
    and in a nested install (whose `workflow/` is its own repo), they are what a plain `ls-tree` printed."""
    return _git(["ls-tree", "--full-tree", "--name-only", ref, f"{_repo_prefix()}{rel}"], check=False)


def _json_at_ref(ref: str, rel: str):
    """A workspace-relative JSON file as recorded at a git ref, or None when unreadable."""
    proc = _git(["show", f"{ref}:{_repo_prefix()}{rel}"], check=False)
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return None


def _phase_json_at_ref(ref: str, phase_id: str):
    return _json_at_ref(ref, f"works/phases/active/{phase_id}/phase.json")


def _phases_at_ref(ref: str):
    """Every active phase.json as recorded at a git ref (ordered), or None if the ref is unreadable.

    Lets the gate read another stream's state (main, `origin/main`, a phase branch)
    without switching checkouts -- pre-merge, main's copy of a phase branch's state is stale.
    """
    proc = _ls_tree(ref, "works/phases/active/")
    if proc.returncode != 0:
        return None
    prefix = _repo_prefix()
    phases = []
    for line in proc.stdout.splitlines():
        entry = line.strip().rstrip("/")  # a full repo path
        if not entry:
            continue
        raw = _git(["show", f"{ref}:{entry}/phase.json"], check=False)
        if raw.returncode != 0:
            continue
        try:
            data = json.loads(raw.stdout)
        except ValueError:
            continue
        data.setdefault("path", entry[len(prefix):] if prefix and entry.startswith(prefix) else entry)  # workspace-relative, as all_active_phases
        phases.append(data)
    phases.sort(key=lambda d: (d.get("order", 999999), id_sort_key(d.get("id", ""), d.get("created_at"))))  # phase_dirs' order
    return phases


def _slices_at_ref(ref: str, phase_id: str):
    """Every slice.json of one phase as recorded at a git ref (ordered), or None if unreadable.

    The cross-stream half of `_phases_at_ref`: a phase branch's slice progress exists only on
    that branch until the merge, so reading it needs the tree at the ref, not the checkout.
    """
    proc = _ls_tree(ref, f"works/phases/active/{phase_id}/slices/")
    if proc.returncode != 0:
        return None
    slices = []
    for line in proc.stdout.splitlines():
        entry = line.strip().rstrip("/")  # a full repo path
        if not entry:
            continue
        raw = _git(["show", f"{ref}:{entry}/slice.json"], check=False)
        if raw.returncode != 0:
            continue
        try:
            data = json.loads(raw.stdout)
        except ValueError:
            continue
        slices.append(data)
    slices.sort(key=lambda d: d.get("order", 999999))
    return slices


def _worktree_entries(cwd=None) -> list:
    """`[(path, ref-or-None)]` for every worktree git registers in the repo at `cwd` (ROOT by default),
    from `git worktree list --porcelain`; `ref` is `refs/heads/<name>`, or None when detached/bare."""
    return _parse_worktree_list(_git(["worktree", "list", "--porcelain"], cwd=cwd).stdout)


def _parse_worktree_list(text: str) -> list:
    """`git worktree list --porcelain` output -> `[(path, ref-or-None)]` (see `_worktree_entries`)."""
    entries, path, ref = [], None, None
    for line in text.splitlines() + [""]:
        if line.startswith("worktree "):
            path, ref = line[len("worktree "):], None
        elif line.startswith("branch "):
            ref = line[len("branch "):]
        elif not line.strip() and path is not None:
            entries.append((path, ref))
            path, ref = None, None
    return entries


def _rev_parse(ref: str, cwd=None):
    proc = _git(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=cwd, check=False)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None
