"""The teardown's parts: the regenerable caches it may discard, unstamped worktrees, and the nested teardown
(`_parallel_teardown_nested`)."""
from __future__ import annotations

import os
import shlex
from pathlib import Path

from wf_store import HOST_ROOT, NESTED, ROOT, shown, WORKFLOW_CMD
from wf_model import _git_work_tree_root, _main_host_checkout, nested_repo_path, nested_repos
from wf_stamp import write_json
from wf_ids import append_event
from wf_gitio import _git, _git_available, _parse_worktree_list, _phase_json_at_ref, _worktree_entries
from wf_section import rebuild_index_and_state

from wf_repos import _repo_git


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cloud_lease": (
        'cloud_lease',
    ),
    "wf_cloud_checkout": (
        'cloud_lease_release', 'cloud_phase_checkout_problem',
    ),
}


# P105: the regenerable caches the paired teardown discards without --discard-ignored: an ignored directory by one of
# these exact names, at any depth (and whatever lies inside one). A symlink is discarded too: `git worktree remove`
# unlinks it and never follows it, so its target survives. Any other ignored path still stops the teardown.
DISCARDABLE_CACHE_DIRS = (".pytest_cache", ".ruff_cache", ".mypy_cache", "__pycache__", ".venv", "node_modules", ".next",
                          ".turbo", ".playwright-cli")
TEARDOWN_DISCARD_ADVICE = ("teardown discards known caches and symlinks itself; for anything else it lists, {cmd} worktree teardown {P} "
                           "--discard-ignored, only on the operator's word or when you know what each one is")


def _discardable_ignored(where, entry: str) -> bool:
    """True for one `_ignored_worktree_files` entry of the checkout at `where` that teardown deletes without asking
    (P105): a symlink (unlinked by `git worktree remove`, never followed), a directory named in DISCARDABLE_CACHE_DIRS,
    or a path inside one. Judged by exact name on disk, without following a link; anything else is False."""
    full = os.path.join(str(where), entry.rstrip("/"))
    if os.path.islink(full):
        return True
    parts = Path(entry.rstrip("/")).parts
    if not parts:
        return False
    inside = [i for i, part in enumerate(parts[:-1]) if part in DISCARDABLE_CACHE_DIRS]
    if inside:  # a path inside a cache directory: that directory must be a real one, not a link to elsewhere
        cache = os.path.join(str(where), *parts[:inside[0] + 1])
        return os.path.isdir(cache) and not os.path.islink(cache)
    return entry.endswith("/") and parts[-1] in DISCARDABLE_CACHE_DIRS and os.path.isdir(full)


def _ignored_worktree_files(path, skip=()) -> list:
    """The ignored, worktree-only files and directories in the checkout at `path`, as git lists them
    (`ls-files --others --ignored --exclude-standard --directory`), minus the entries in `skip`.
    `git worktree remove` deletes these without asking, so the paired teardown lists them first.
    git also lists a directory holding only ignored entries beside those entries; the directory
    line is dropped then, so each path is named once."""
    proc = _git(["ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"], cwd=path)
    entries = [entry for entry in proc.stdout.split("\0") if entry and entry not in skip]
    return [entry for entry in entries
            if not (entry.endswith("/") and any(other != entry and other.startswith(entry) for other in entries))]


def _detached_orphans(worktree, base_sha):
    """`(short HEAD, count)` when the checkout at `worktree` is detached with commits beyond `base_sha`
    that no branch, tag or remote ref holds -- removing it would orphan them -- else None. The host
    worktree's orphan rule (P35), shared with each repo worktree of a set (P40.S8)."""
    if _git(["symbolic-ref", "-q", "HEAD"], cwd=worktree, check=False).returncode == 0:
        return None
    keep = [base_sha] if base_sha else []
    proc = _git(["rev-list", "--count", "HEAD", "--not", *keep, "--branches", "--tags", "--remotes"], cwd=worktree, check=False)
    orphans = int(proc.stdout.strip() or 0) if proc.returncode == 0 else 0
    if not orphans:
        return None
    return _git(["rev-parse", "--short", "HEAD"], cwd=worktree, check=False).stdout.strip(), orphans


def _unstamped_worktrees(host_wt, execution: dict) -> list:
    """P40.S8 (S2 §19's scan): every git work tree inside the host worktree `host_wt` that the phase's
    stamp does not name, as `[{"path", "main", "name", "branch", "standalone"}]` sorted by path; [] when
    there is none, or when git cannot run (it never raises: `validate` calls it too). Removing the host
    worktree would delete such a tree with everything in it, uncommitted work included, so
    `worktree teardown` refuses each one always (`--discard-ignored` never covers it) and `validate`
    warns. Shared by both, and it runs in single-repo nested installs too. The union of two sources:

    * the host worktree's ignored entries (`ls-files --others --ignored --directory`), minus the nested
      worktree, each walked for a `.git` file or dir: the entry itself, else each of its subdirectories
      -- two levels at most, enough for a repo at `<path>` or `<dir>/<path>`; symlinks never followed
      (an UNignored one shows as untracked and is already refused as the host worktree's uncommitted work);
    * every registered repo's `git worktree list` paths under the host worktree that exist on disk
      (multi-repo only; a stale registration holds no files).

    Excluded: the nested worktree and every stamped `execution.repos.<n>.worktree`. Per tree: `main` is
    the checkout it belongs to (`git -C <main> worktree remove <path>`), `name` the registry name when
    that is a registered repo, `branch` its branch (None when detached), and `standalone` marks a
    repository of its own (a `.git` directory), which no `worktree remove` applies to."""
    host_wt = Path(host_wt)
    host_real = os.path.realpath(str(host_wt))
    repos = execution.get("repos") if isinstance(execution.get("repos"), dict) else {}
    exclude = {os.path.realpath(value["worktree"]) for value in repos.values()
               if isinstance(value, dict) and isinstance(value.get("worktree"), str)}
    if isinstance(execution.get("worktree"), str):
        exclude.add(os.path.realpath(execution["worktree"]))
    nested_rel = f"{Path(os.path.relpath(ROOT, HOST_ROOT)).as_posix()}/" if HOST_ROOT is not None else None
    found = {}

    def add(path, **known):
        real = os.path.realpath(str(path))
        if real in exclude or not real.startswith(host_real + os.sep):
            return
        entry = found.setdefault(real, {"path": str(path), "main": None, "name": None, "branch": None, "standalone": False})
        entry.update({key: value for key, value in known.items() if value is not None})

    proc = _repo_git(host_wt, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory")
    if proc is not None and proc.returncode == 0:
        for entry in proc.stdout.split("\0"):
            if not entry.endswith("/") or entry == nested_rel:
                continue
            top = host_wt / entry.rstrip("/")
            if top.is_symlink() or not top.is_dir():
                continue
            if os.path.lexists(str(top / ".git")):
                add(top)
                continue
            try:
                children = sorted(child for child in top.iterdir() if child.is_dir() and not child.is_symlink())
            except OSError:
                continue
            for child in children:
                if os.path.lexists(str(child / ".git")):
                    add(child)
    mains = {}
    for repo in nested_repos():
        if not (isinstance(repo, dict) and isinstance(repo.get("path"), str)):
            continue
        main = nested_repo_path(repo)
        if not _git_work_tree_root(main):
            continue
        mains[os.path.realpath(str(main))] = repo.get("name")
        listing = _repo_git(main, "worktree", "list", "--porcelain")
        if listing is None or listing.returncode != 0:
            continue
        for path, ref in _parse_worktree_list(listing.stdout):
            if os.path.lexists(path):
                branch = ref[len("refs/heads/"):] if ref and ref.startswith("refs/heads/") else None
                add(path, main=main, name=repo.get("name"), branch=branch)
    for entry in found.values():
        if entry["main"] is not None:
            continue
        path = Path(entry["path"])
        main = _main_host_checkout(path)
        if (path / ".git").is_dir() or os.path.realpath(str(main)) == os.path.realpath(str(path)):
            entry["standalone"] = True
            continue
        entry["main"] = main
        entry["name"] = mains.get(os.path.realpath(str(main)))
        head = _repo_git(path, "symbolic-ref", "-q", "--short", "HEAD")
        entry["branch"] = (head.stdout.strip() or None) if head is not None and head.returncode == 0 else None
    return sorted(found.values(), key=lambda entry: entry["path"])


def _unstamped_refusal(phase_id: str, host_wt, found: list, execution: dict, branch: str, branch_exists: bool) -> str:
    """`worktree teardown`'s refusal item for `_unstamped_worktrees` (P40.S8, S2 §19): each tree named,
    with its ways out -- removed by hand against its own repo after its branch is integrated, or, in a
    multi-repo host, adopted into the set (`worktree add-repo --adopt`, from inside the set) when it
    sits at a registered repo's path and that repo is not stamped yet."""
    q = shlex.quote
    stamped = execution.get("repos") if isinstance(execution.get("repos"), dict) else {}
    registry = {repo.get("name"): repo for repo in nested_repos() if isinstance(repo, dict)}
    lines = [f"the host worktree {host_wt} holds {len(found)} git work tree(s) {phase_id}'s stamp does not name; removing the host worktree "
             f"would delete each with everything in it, uncommitted work included, so worktree teardown refuses them always "
             f"(--discard-ignored does not cover them):"]
    for tree in found:
        path = tree["path"]
        if tree["standalone"]:
            lines.append(f"      {path}: a git repository of its own, not a worktree")
            lines.append(f"        move it out of the host worktree first (after pushing or integrating its work)")
            continue
        on = f"on {tree['branch']}" if tree["branch"] else "detached"
        lines.append(f"      {path}: a worktree of {tree['main']}, {on}")
        after = f"after integrating {tree['branch']}" if tree["branch"] else "after putting its commits on a branch"
        lines.append(f"        remove it by hand {after}: git -C {q(str(tree['main']))} worktree remove {q(path)}")
        repo = registry.get(tree["name"]) if tree["name"] else None
        if (repo is not None and tree["name"] not in stamped and isinstance(repo.get("path"), str)
                and os.path.realpath(path) == os.path.realpath(os.path.join(str(host_wt), repo["path"]))):
            lines.append(f"        or adopt it into the set, from inside the set: cd {q(str(host_wt))} && {WORKFLOW_CMD} worktree add-repo {phase_id} "
                         f"--repo {tree['name']}={tree['branch'] or '<branch>'} --adopt (then merge the phase branch again and re-run this teardown)")
    if not branch_exists:
        lines.append(f"    note: the phase branch {branch} is gone, so a repo stamped on it after its last merge (worktree add-repo) is missing from "
                     f"this copy of phase.json and is refused here as unstamped -- the safe outcome")
    return "\n".join(lines)


def _unstamped_set_warning(phase_id: str, execution: dict):
    """`validate`'s row for `_unstamped_worktrees` (P40.S8, S2 §18): the warning text, or None. Only for
    a LIVE host worktree (`host_worktree` set and on disk), nested only. A warning, never an error:
    `--update` runs `validate` with check=True after its writes, and a downstream phase trips it. The phase
    branch's stamp counts too: a mid-phase `worktree add-repo` commits its stamp there only, so the
    default stream's copy lacks it until the merge (teardown runs after the merge and reads its own)."""
    host_wt = execution.get("host_worktree")
    if NESTED is None or not isinstance(host_wt, str) or not Path(host_wt).is_dir():
        return None
    found = _unstamped_worktrees(host_wt, execution)
    if found and isinstance(execution.get("branch"), str) and execution["branch"].strip():
        try:
            branch_copy = _phase_json_at_ref(f"refs/heads/{execution['branch']}", phase_id)
        except SystemExit:  # no git binary: keep what the local stamp says
            branch_copy = None
        repos = ((branch_copy or {}).get("execution") or {}).get("repos") if isinstance(branch_copy, dict) else None
        on_branch = {os.path.realpath(value["worktree"]) for value in (repos.values() if isinstance(repos, dict) else ())
                     if isinstance(value, dict) and isinstance(value.get("worktree"), str)}
        found = [tree for tree in found if os.path.realpath(tree["path"]) not in on_branch]
    if not found:
        return None
    listed = ", ".join(tree["path"] for tree in found)
    if nested_repos():
        return (f"{phase_id}'s host worktree holds git worktrees it did not stamp: {listed} -- worktree teardown will refuse them; adopt them from "
                f"inside the set (worktree add-repo {phase_id} --repo <name>=<branch> --adopt) or remove them by hand after integrating their branches")
    return (f"{phase_id}'s host worktree holds git worktrees it did not stamp: {listed} -- worktree teardown will refuse them; remove them by hand "
            f"after integrating their branches (git -C <repo> worktree remove <path>)")


def _teardown_set_repos(execution: dict) -> list:
    """P40.S8: a worktree set's stamped repos as `worktree teardown` handles them, one dict per
    `execution.repos.<name>` in stamp order: `name`; `wt`, the stamped worktree (None once torn down);
    `live` (on disk); `main`, its repo's MAIN checkout -- the registry path under the main host checkout,
    else (a name the registry dropped) the checkout a live worktree's common git dir names, else None;
    `entries`, `main`'s `worktree list`; and the stamp's `branch`, `base`, `base_sha`, `created`. [] when
    the block has no `repos`, as in every single-repo and at-root phase."""
    repos = execution.get("repos")
    if not isinstance(repos, dict):
        return []
    registry = {repo.get("name"): repo for repo in nested_repos() if isinstance(repo, dict)}
    out = []
    for name, value in repos.items():
        if not isinstance(value, dict):
            continue
        wt = value.get("worktree") if isinstance(value.get("worktree"), str) and value.get("worktree") else None
        live = bool(wt) and Path(wt).exists()
        main = None
        repo = registry.get(name)
        if repo is not None and isinstance(repo.get("path"), str) and _git_work_tree_root(nested_repo_path(repo)):
            main = nested_repo_path(repo)
        elif live and _git_work_tree_root(Path(wt)):
            candidate = _main_host_checkout(Path(wt))
            if os.path.realpath(str(candidate)) != os.path.realpath(wt):
                main = candidate
        listing = _repo_git(main, "worktree", "list", "--porcelain") if main is not None else None
        branch, sha = value.get("branch"), value.get("base_sha")
        out.append({"name": name, "wt": wt, "live": live, "main": main,
                    "entries": _parse_worktree_list(listing.stdout) if listing is not None and listing.returncode == 0 else [],
                    "branch": branch if isinstance(branch, str) and branch.strip() else None, "base": value.get("base"),
                    "base_sha": sha if isinstance(sha, str) and sha else None, "created": value.get("branch_created") is True})
    return out


def _set_repo_teardown_problems(repo: dict, ignored: list) -> list:
    """The guards on one live stamped repo worktree (P40.S8, S2 §19), the host worktree's own: it must be
    a worktree of its repo (else no `worktree remove` applies, and removing the host worktree would delete
    it); uncommitted work; a detached HEAD holding commits no ref keeps. Its ignored, worktree-only files
    are appended to `ignored`, for the one combined list `--discard-ignored` covers."""
    q = shlex.quote
    name, wt, main = repo["name"], repo["wt"], repo["main"]
    label = f"repo {name}"
    if not _git_work_tree_root(Path(wt)):
        return [f"{label}: its stamped worktree {wt} is not a git work tree root (its .git is gone, or it is a plain directory), so no git worktree "
                f"remove applies, and removing the host worktree would delete it with everything in it -- move what it holds out of the host "
                f"worktree, or delete it by hand, then re-run"]
    if main is None:
        return [f"{label}: its main checkout cannot be found (no registered repo is named {name}, and {wt} names no other checkout), so its "
                f"worktree cannot be removed against it -- re-register it ({WORKFLOW_CMD} repo add <path> --name {name}), then re-run"]
    if not any(os.path.realpath(path) == os.path.realpath(wt) for path, _ref in repo["entries"]):
        return [f"{label}: {wt} is a git work tree, but not a worktree of {name} (git -C {main} worktree list does not list it), so it cannot be "
                f"removed against {name}, and removing the host worktree would delete it -- move it out of the host worktree first, then re-run"]
    problems = []
    dirty = _git(["status", "--porcelain", "--untracked-files=normal"], cwd=wt).stdout.splitlines()
    if dirty:
        problems.append(f"{label}: its worktree {wt} has uncommitted work (commit it on {repo['branch']}, or move or discard it):\n"
                        + "\n".join(f"      {line}" for line in dirty))
    ignored += [(wt, entry) for entry in _ignored_worktree_files(wt)]
    orphan = _detached_orphans(wt, repo["base_sha"])
    if orphan:
        problems.append(f"{label}: its worktree {wt} is detached at {orphan[0]} with {orphan[1]} commit(s) beyond the base that no branch, tag or "
                        f"remote ref holds; removing it would orphan them -- put them on a branch first "
                        f"(git -C {q(wt)} switch -c <name>, or switch {repo['branch']} to them)")
    return problems


def _parallel_teardown_nested(args: argparse.Namespace, pdir: Path, data: dict, execution: dict,
                              branch: str, branch_exists: bool, discard_ignored: bool, cloud: bool = False, retire=None):
    """`worktree teardown` in a nested personal install (P35): retire the host + nested worktree pair.

    Run from the default stream of the nested repo, after `phase/...` is merged there (the caller
    checked it). Order (P35.S2 (d), (e); Decisions 11, 19):

    1. every guard first, in one combined report, with nothing touched: uncommitted work in the
       nested worktree; ignored, worktree-only files in either worktree (`git worktree remove`
       deletes them silently, so they are listed and refused unless `--discard-ignored`; P105: known caches,
       DISCARDABLE_CACHE_DIRS, and symlinks are discarded without the flag and listed as discarded); uncommitted
       work in the host worktree; a detached host worktree holding commits no ref keeps (orphaned
       at removal);
    2. the nested worktree, ALWAYS first -- removing the host worktree first exits 0 and silently
       deletes the nested worktree inside it, untracked state included;
    3. the host worktree;
    4. the host branch: deleted (`-D`; `-d` measures against HEAD) only when the engine created it
       and it has 0 commits beyond `host_base_sha`; otherwise kept -- it is the operator's, integrated
       by the host's own custom (Decision 18), and the engine never pushes, opens or merges it;
    5. the nested `phase/...` branch, as at root; a registration left in either repo is pruned.

    The whole `execution` block is cleared at the end (L4), into the `phase_parallel_torndown` event.
    A failure after the first removal prints the exact remaining commands; a re-run of this command
    resumes too, since every step skips what is already gone and the block is cleared last.

    A worktree SET (P40.S8, S2 §19) adds its repo half, gated on the stamp's `execution.repos`, so a
    single-repo pair runs exactly the steps above: each stamped repo worktree is guarded like the host
    worktree (uncommitted work, ignored files, detached orphans) and removed FIRST, before the nested
    worktree, with `git -C <main> worktree remove`, against its repo's main checkout (no `--force`: a
    plain remove deletes ignored files, as the host's does; the guards cover the rest); one gone from
    disk but still registered is pruned there before any branch step (a stale registration holds its
    branch). A repo branch is deleted (`-D`, against its `base_sha`) only when the set created it, it
    has 0 commits beyond `base_sha` and no other worktree holds it; reused and adopted branches are the
    operator's and stay. In EVERY
    nested teardown, single-repo too, a git work tree inside the host worktree that the stamp does not
    name (`_unstamped_worktrees`) is refused, `--discard-ignored` or not: removing the host worktree
    would delete it with its uncommitted work. The stamp read is this copy of phase.json, merged from
    the phase branch, so a repo `worktree add-repo` stamped after the last merge is refused as unstamped.

    0.14.0, a linked checkout (`cloud`): nothing is merged. The nested worktree is the phase's own linked checkout, whose
    tracked files never count as truth: it is checked for what sikstack lacks (a journal, a change past its base:
    refused, naming sync there) instead of git's dirt, then removed with --force, and the phase branch is deleted with
    -D; the host and repo halves keep every guard above. The execution block, its lease with it, is cleared in this
    command's one batch. A phase checkout whose folder is gone releases its lease here (a stale lease). Only the holder's
    parent gets here: the boundary refuses any other checkout's teardown of a leased phase (wf_cloud_lease.cloud_lease_refusal).

    `retire` (P130-3g, `phase archive <P>`; wf_retire): the same guards and steps, except that the ignored files that
    are not caches or symlinks never refuse -- `retire["save"]` moves them out before any removal -- and in local mode an
    unmerged phase branch is kept, not refused. Nothing is written to phase.json and nothing rebuilt (the archive does
    both); the kept branches come back as `[(label, main checkout, branch)]` with the saved folder."""
    q = shlex.quote
    host = HOST_ROOT
    nested_wt = execution.get("worktree")
    host_wt = execution.get("host_worktree")
    host_branch = execution.get("host_branch")
    base_sha = execution.get("host_base_sha")
    created = execution.get("host_branch_created") is True
    nested_live = bool(nested_wt) and Path(nested_wt).exists()
    host_live = bool(host_wt) and Path(host_wt).exists()
    host_git = host is not None and _git_available(cwd=host)
    if (host_live or host_branch) and not host_git:
        raise SystemExit(f"the nested install's host {host} is not a git work tree; the paired teardown needs it to retire the host worktree "
                         f"and branch -- nothing was removed")
    set_repos = _teardown_set_repos(execution)  # P40.S8: [] unless a multi-repo set stamped repos
    lease = cloud_lease(data) if cloud else None
    prog = f"{'worktree teardown' if retire is None else 'phase archive'} {args.phase}"  # the command a refusal names
    if cloud and nested_live:
        lacks = cloud_phase_checkout_problem(nested_wt)
        if lacks:
            where = host_wt if host_live else nested_wt
            raise SystemExit(f"{prog} refused -- nothing was removed: the phase checkout at {where} holds {lacks}; "
                             f"run sync there first (cd {q(str(where))} && {WORKFLOW_CMD} sync), then run this again")

    # 1. Every guard, before anything is removed.
    problems, ignored = [], []
    unstamped = _unstamped_worktrees(host_wt, execution) if host_live else []
    if unstamped:
        problems.append(_unstamped_refusal(args.phase, host_wt, unstamped, execution, branch, branch_exists))
    for repo in set_repos:
        if repo["live"]:
            problems += _set_repo_teardown_problems(repo, ignored)
    if nested_live and not cloud:  # cloud: checked above against sikstack, never git (its tracked files are not truth)
        dirty = _git(["status", "--porcelain", "--untracked-files=normal"], cwd=nested_wt).stdout.splitlines()
        if dirty:
            problems.append(f"the nested worktree {nested_wt} has uncommitted work (commit it on {branch} and merge again, or discard it):\n"
                            + "\n".join(f"      {line}" for line in dirty))
        ignored += [(nested_wt, entry) for entry in _ignored_worktree_files(nested_wt)]
    if host_live:
        rel = os.path.relpath(ROOT, host)
        skip = {"CLAUDE.local.md", f"{Path(rel).as_posix().rstrip('/')}/"}  # the engine's copy; the nested worktree (step 2)
        # P40.S8: never a git work tree as a plain ignored path -- the stamped repo worktrees are guarded
        # and removed on their own (step 1), the unstamped ones refused above
        skip |= {f"{Path(os.path.relpath(os.path.realpath(path), os.path.realpath(host_wt))).as_posix()}/"
                 for path in [repo["wt"] for repo in set_repos if repo["wt"]] + [tree["path"] for tree in unstamped]}
        ignored += [(host_wt, entry) for entry in _ignored_worktree_files(host_wt, skip)]
        dirty = _git(["status", "--porcelain", "--untracked-files=normal"], cwd=host_wt).stdout.splitlines()
        if dirty:
            problems.append(f"the host worktree {host_wt} has uncommitted work "
                            f"({f'commit it on {host_branch}' if host_branch else 'it is detached: put it on a branch'}, or move or discard it):\n"
                            + "\n".join(f"      {line}" for line in dirty))
        orphan = _detached_orphans(host_wt, base_sha)
        if orphan:
            problems.append(f"the host worktree {host_wt} is detached at {orphan[0]} with {orphan[1]} commit(s) beyond the base that no branch, tag or "
                            f"remote ref holds; removing it would orphan them -- put them on a branch first "
                            f"(git -C {q(host_wt)} switch -c <name>" + (f", or switch {host_branch} to them)" if host_branch else ")"))
    # P105: known caches and symlinks are discarded without the flag; only the rest needs it.
    discarded = [(where, entry) for where, entry in ignored if _discardable_ignored(where, entry)]
    ignored = [(where, entry) for where, entry in ignored if (where, entry) not in discarded]
    if ignored and not discard_ignored and retire is None:
        problems.append("ignored, worktree-only files would be deleted with the worktrees (git worktree remove does not ask); "
                        f"teardown discards known caches ({', '.join(DISCARDABLE_CACHE_DIRS)}) and symlinks itself, but not these:\n"
                        + "\n".join(f"      {os.path.join(where, entry)}" for where, entry in ignored)
                        + f"\n    move them out first, or, only on the operator's word or when you know what each one is, delete them: "
                        f"{WORKFLOW_CMD} worktree teardown {args.phase} --discard-ignored")
    if problems:
        lines = [f"{prog} refused -- nothing was removed:"]
        lines += [f"{i}. {problem}" for i, problem in enumerate(problems, 1)]
        raise SystemExit("\n".join(lines))

    # P40.S8: each repo branch's fate, decided before any removal like the host branch's below:
    # `(repo, delete, keep reason, exists)`. Deleted only when the set created it, it has 0 commits
    # beyond the stamped base_sha and no worktree but the stamped one (removed first) holds it.
    repo_fates = []
    for repo in set_repos:
        rbranch, main = repo["branch"], repo["main"]
        if not rbranch:
            continue
        if main is None:
            repo_fates.append((repo, False, f"its repo's main checkout cannot be found (no registered repo is named {repo['name']})", True))
            continue
        if _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{rbranch}"], cwd=main, check=False).returncode != 0:
            repo_fates.append((repo, False, None, False))
            continue
        holders = [path for path, ref in repo["entries"] if ref == f"refs/heads/{rbranch}"
                   and not (repo["wt"] and os.path.realpath(path) == os.path.realpath(repo["wt"]))]
        ahead = None
        if repo["base_sha"]:
            proc = _git(["rev-list", "--count", f"{repo['base_sha']}..refs/heads/{rbranch}"], cwd=main, check=False)
            ahead = int(proc.stdout.strip()) if proc.returncode == 0 and proc.stdout.strip().isdigit() else None
        if holders:
            reason = f"it is checked out in {holders[0]}"
        elif not repo["created"]:
            reason = "branch_created is false: it existed before the set took it (reused, or adopted with worktree add-repo --adopt), so it is the operator's"
        elif ahead is None:
            reason = f"its commits beyond the base {repo['base_sha']} could not be counted"
        elif ahead:
            reason = f"it has {ahead} commit(s) beyond its base {repo['base']} ({repo['base_sha'][:12]})"
        else:
            reason = None
        repo_fates.append((repo, reason is None, reason, True))

    # The host branch's fate is decided before any removal (its commits do not change).
    delete_host_branch, keep_reason = False, None
    host_branch_exists = bool(host_branch) and host_git and _git(
        ["rev-parse", "--verify", "--quiet", f"refs/heads/{host_branch}"], cwd=host, check=False).returncode == 0
    if host_branch_exists:
        holders = [path for path, ref in _worktree_entries(cwd=host) if ref == f"refs/heads/{host_branch}"
                   and not (host_wt and os.path.realpath(path) == os.path.realpath(host_wt))]
        ahead = None
        if base_sha:
            proc = _git(["rev-list", "--count", f"{base_sha}..refs/heads/{host_branch}"], cwd=host, check=False)
            ahead = int(proc.stdout.strip()) if proc.returncode == 0 and proc.stdout.strip().isdigit() else None
        if holders:
            keep_reason = f"it is checked out in {holders[0]}"
        elif not created:
            keep_reason = "it existed before worktree start, which reused it"
        elif ahead is None:
            keep_reason = f"its commits beyond the base {base_sha} could not be counted"
        elif ahead:
            keep_reason = f"it has {ahead} commit(s) beyond its base {execution.get('host_base')} ({base_sha[:12]})"
        else:
            delete_host_branch = True

    # 2-5. The removals, nested half first. Each entry: (label, git args, cwd). A worktree already
    # gone from disk but still registered is pruned instead, before the branches: a stale
    # registration still holds its branch, so `branch -D`/`-d` would refuse.
    def registered(repo, path):
        return any(os.path.realpath(p) == os.path.realpath(path) for p, _ref in _worktree_entries(cwd=repo))

    steps = []
    for repo in set_repos:  # P40.S8: the repo worktrees first, each against its repo's main checkout
        if not repo["wt"] or repo["main"] is None:
            continue
        if repo["live"]:
            steps.append((f"repo {repo['name']} worktree {repo['wt']}", ["worktree", "remove", repo["wt"]], repo["main"]))
        elif registered(repo["main"], repo["wt"]):
            steps.append((f"the stale registration of {repo['wt']} (git worktree prune in {repo['main']})", ["worktree", "prune"], repo["main"]))
    if nested_live:
        steps.append((f"nested worktree {nested_wt}", ["worktree", "remove", *(["--force"] if cloud else []), str(nested_wt)], ROOT))
    elif nested_wt and registered(ROOT, nested_wt):
        steps.append((f"the stale registration of {nested_wt} (git worktree prune in {ROOT})", ["worktree", "prune"], ROOT))
    if host_live:
        steps.append((f"host worktree {host_wt}", ["worktree", "remove", str(host_wt)], host))
    elif host_wt and host_git and registered(host, host_wt):
        steps.append((f"the stale registration of {host_wt} (git worktree prune in {host})", ["worktree", "prune"], host))
    for repo, delete, _reason, _exists in repo_fates:
        if delete:
            steps.append((f"repo {repo['name']} branch {repo['branch']} (created for the set, no commits beyond its base)",
                          ["branch", "-D", repo["branch"]], repo["main"]))
    if delete_host_branch:
        steps.append((f"host branch {host_branch} (created by worktree start, no commits beyond its base)",
                      ["branch", "-D", host_branch], host))
    keep_branch = (retire is not None and branch_exists and not cloud  # the retire keeps an unmerged phase branch
                   and _git(["merge-base", "--is-ancestor", branch, "HEAD"], check=False).returncode != 0)
    if branch_exists and not keep_branch:  # -d refuses an unmerged branch: a free second check; in cloud mode it holds no truth, so -D
        steps.append((f"branch {branch}", ["branch", "-D" if cloud else "-d", branch], ROOT))

    def command(git_args, cwd):
        return f"git -C {q(str(cwd))} " + " ".join(q(part) for part in git_args)

    saved = retire["save"](ignored) if retire is not None and ignored else None  # moved out before any removal
    removed = []
    for i, (label, git_args, cwd) in enumerate(steps):
        proc = _git(git_args, cwd=cwd, check=False)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
            done = "".join(f"\nremoved {item}" for item in removed) or "\nnothing was removed yet"
            done += f"\nsaved the ignored, worktree-only files to {saved[0]}" if saved else ""
            rest = "\n".join(f"  {command(a, c)}" for _l, a, c in steps[i:])
            raise SystemExit(
                f"{command(git_args, cwd)} failed: {detail}{done}\n"
                f"fix the cause, then re-run {WORKFLOW_CMD} {prog}{' --force' if getattr(args, 'force', False) else ''} (it resumes), "
                f"or finish by hand, in this order:\n{rest}\n"
                f"  then delete the execution block from {shown(pdir)}/phase.json")
        removed.append(label)

    pruned = []  # a registration a successful `worktree remove` still left behind
    left = [(repo["main"], repo["wt"]) for repo in set_repos if repo["main"] is not None]
    for repo, path in (*left, (ROOT, nested_wt), (host, host_wt)):
        if not path or (repo is host and not host_git):
            continue
        if registered(repo, path):
            _git(["worktree", "prune"], cwd=repo, check=False)
            pruned.append(str(repo))

    if cloud:
        cloud_lease_release(args.phase)
    if retire is None:
        old = data.pop("execution")
        write_json(pdir / "phase.json", data)
        event = {"repos": [repo["name"] for repo in set_repos]} if set_repos else {}
        append_event("phase_parallel_torndown", phase=args.phase, branch=branch, host_branch=host_branch, **event, execution=old)
        rebuild_index_and_state()
    print(f"phase {args.phase} parallel checkout pair retired (nested install)")
    for item in removed:
        print(f"removed {item}")
    if not removed:
        print("nothing to remove (both worktrees and the branch were already gone)")
    for repo in pruned:
        print(f"pruned a stale worktree registration in {repo}")
    if discarded:
        print(f"discarded {len(discarded)} known cache(s) and symlink(s) with the worktrees (a symlink is unlinked, its target kept): "
              + ", ".join(os.path.join(where, entry) for where, entry in discarded))
    if saved:  # (folder, [each path inside it])
        print(f"saved {len(ignored)} ignored, worktree-only path(s) to {saved[0]}, each at its path in the set: {', '.join(saved[1])}")
    elif ignored:
        print(f"deleted {len(ignored)} ignored, worktree-only path(s) with the worktrees (--discard-ignored)")
    kept_repo_branch = False
    for repo, delete, reason, exists in repo_fates:  # P40.S8
        if delete:
            continue
        if exists:
            kept_repo_branch = True
            print(f"kept repo {repo['name']}'s branch {repo['branch']}: {reason}")
        else:
            print(f"repo {repo['name']}'s branch {repo['branch']} is already gone; nothing to keep")
    if kept_repo_branch:
        print(f"each repo branch follows its repo's own custom (repo convention --repo <name>): integrate it there; "
              f"the engine pushed, opened and merged nothing")
    if not host_branch:
        print("no host branch: the host worktree was detached (cut by an engine before 0.10.0), so there is no branch to keep or delete")
    if host_branch and not delete_host_branch:
        if host_branch_exists:
            print(f"kept host branch {host_branch}: {keep_reason}")
            print(f"the host side follows the host's own custom (repo convention): the branch is yours for the PR; "
                  f"the engine pushed, opened and merged nothing")
        else:
            print(f"host branch {host_branch} is already gone; nothing to keep")
    if retire is None:
        print(f"execution=cleared (the phase_parallel_torndown event keeps it: branch={branch}, host_branch={host_branch or '- (detached)'})")
    if cloud:
        if lease is not None and not nested_live:
            print(f"lease released: the phase checkout's folder {nested_wt} is gone, so its lease ({lease['checkout']}) is released here (a stale lease)")
        elif lease is not None:
            print(f"lease released: {lease['checkout']} held it")
        if retire is None:
            print(f"the execution block and its lease leave sikstack in this command's one batch; nothing was merged ({args.phase} runs on the default stream again unless it is done)")
    elif retire is None:
        print("phase.json changed -- commit it in the nested repo with the rest of the merge cleanup")
    if retire is None:
        return None
    if keep_branch:
        print(f"kept branch {branch}: it is not merged into the workflow repo's checked-out branch (the archive manifest names its tip)")
    kept = [(f"repo {repo['name']}", repo["main"], repo["branch"]) for repo, delete, _r, exists in repo_fates if exists and not delete]
    kept += [("host", host, host_branch)] if host_branch_exists and not delete_host_branch else []
    kept += [("workflow", ROOT, branch)] if keep_branch else []
    return {"saved": saved[0] if saved else None, "kept": kept}
