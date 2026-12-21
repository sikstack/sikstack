"""A phase's leftover scratch (P156). The scratch form (reference/scratch.md) is one detached git worktree whose folder
sits directly under the system temp root (`mktemp -d "${TMPDIR:-/tmp}/sikstack-<name>-XXXXXX"`, then `git -C <repo>
worktree add --detach <dir>`), removed with `git -C <repo> worktree remove --force <dir>`. A run that dies before its
remove leaves a registered worktree. `close <P>` sweeps only the phase's own, named `sikstack-<phase id>-` plus
mktemp's random tail (`sweep`): from each of the workspace's repos, every registered worktree by that name directly
under a temp root is removed, and one whose folder is gone loses its registration the same way. Scratch named for a
job instead of a phase is not swept and is removed by whoever made it: the code reader's `sikstack-read-` (it is never
told the phase id) and the stack split's `sikstack-split-`. Only what git lists is touched (never a folder by path
alone), only this phase's name, never a locked one. It imports only wf_store, wf_model and wf_gitio."""
from __future__ import annotations

import os
import re
import shlex
import tempfile
from pathlib import Path

from wf_store import HOST_ROOT, ROOT
from wf_model import MAIN_HOST, nested_repo_path, nested_repos
from wf_gitio import _git


def temp_roots() -> set:
    """The temp roots a scratch folder may sit directly under, resolved: Python's (`$TMPDIR` first, as the shell's
    `${TMPDIR:-/tmp}`) and `/tmp`, for an agent whose shell had no `$TMPDIR`."""
    return {os.path.realpath(root) for root in (tempfile.gettempdir(), "/tmp") if os.path.isdir(root)}


def _name(phase_id: str):
    """The scratch folder's name for `phase_id`: the phase id, then mktemp's tail (letters and digits, no dash), so
    `sikstack-P1-...` never matches a `sikstack-P1-ab-...` of phase P1-ab."""
    return re.compile(rf"sikstack-{re.escape(phase_id)}-[A-Za-z0-9]{{6,}}")


def _repos() -> list:
    """Every checkout whose repository a scratch worktree may hang on: the workspace's own, the host (its main checkout
    too) and each registered repo. A folder that is no git checkout lists nothing."""
    out = [ROOT, HOST_ROOT if HOST_ROOT is not None else ROOT.parent, MAIN_HOST]
    out += [nested_repo_path(repo) for repo in nested_repos() if isinstance(repo, dict) and isinstance(repo.get("path"), str)]
    seen, repos = set(), []
    for path in out:
        if path is not None and Path(path).is_dir() and os.path.realpath(str(path)) not in seen:
            seen.add(os.path.realpath(str(path)))
            repos.append(Path(path))
    return repos


def _listed(repo: Path) -> list:
    """`[(path, locked)]` from `git worktree list --porcelain` in `repo`; [] when git cannot list there."""
    proc = _git(["worktree", "list", "--porcelain"], cwd=repo, check=False)
    if proc.returncode != 0:
        return []
    entries, path, locked = [], None, False
    for line in proc.stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            path, locked = line[len("worktree "):], False
        elif line == "locked" or line.startswith("locked "):
            locked = True
        elif not line.strip() and path is not None:
            entries.append((path, locked))
            path = None
    return entries


def phase_scratch(phase_id: str) -> list:
    """`[{"repo", "path", "gone", "locked"}]`: each registered worktree of the phase's scratch form, once, sorted by
    path -- its folder named `_name(phase_id)` and directly under a `temp_roots()` root."""
    roots, name, found = temp_roots(), _name(phase_id), {}
    for repo in _repos():
        for path, locked in _listed(repo):
            real = os.path.realpath(path)
            if name.fullmatch(os.path.basename(real)) and os.path.dirname(real) in roots and real not in found:
                found[real] = {"repo": repo, "path": path, "gone": not os.path.lexists(path), "locked": locked}
    return sorted(found.values(), key=lambda entry: entry["path"])


def sweep(phase_id: str, dry: bool) -> str:
    """`close`'s sweep of `phase_id`'s leftover scratch worktrees (`phase_scratch`): each removed with
    `git worktree remove --force` against the repo that lists it (a gone folder: its registration only), or, with
    `dry`, named. A locked one is kept and named; a failed remove is named with git's reason, never fatal. The note
    for the close's step line: "" when there is none."""
    found = phase_scratch(phase_id)
    if not found:
        return ""
    if dry:
        return "would remove the phase's leftover scratch worktree(s): " + ", ".join(
            f"{e['path']}{' (folder gone: its registration)' if e['gone'] else ''}{' (locked: kept)' if e['locked'] else ''}" for e in found)
    removed, pruned, kept = [], [], []
    for entry in found:
        if entry["locked"]:
            kept.append(f"{entry['path']} (locked: to drop it, git -C {shlex.quote(str(entry['repo']))} worktree unlock "
                        f"{shlex.quote(entry['path'])}, then close again)")
            continue
        proc = _git(["worktree", "remove", "--force", entry["path"]], cwd=entry["repo"], check=False)
        if proc.returncode != 0:
            kept.append(f"{entry['path']} ({(proc.stderr or proc.stdout).strip() or proc.returncode})")
        else:
            (pruned if entry["gone"] else removed).append(entry["path"])
    parts = [f"removed {len(removed)} leftover scratch worktree(s): {', '.join(removed)}"] if removed else []
    parts += [f"pruned {len(pruned)} whose folder was gone: {', '.join(pruned)}"] if pruned else []
    parts += [f"kept {len(kept)}: {', '.join(kept)}"] if kept else []
    return "; ".join(parts)
