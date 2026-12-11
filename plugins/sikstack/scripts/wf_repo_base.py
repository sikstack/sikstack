"""The git side's lowest layer: `_find_phase_dir`, the product pathspec, the default branch and the review base (from
wf_record_git), the worktree set test, and the host and repo anchors."""
from __future__ import annotations

import os
import re

from wf_store import HOST_ROOT, REPO_ANCHOR_KEYS, WORKFLOW_CMD
from wf_model import _git_work_tree_root, ACTIVE, ARCHIVED, MAIN_HOST, nested_repo_path, nested_repos, read_json
from wf_gitio import _branch_exists, _git, _git_available, _phase_json_at_ref, _repo_prefix, _rev_parse
import wf_record_git
from wf_cold import (
    archived_phase_dir as cold_archived_phase_dir, folder as cold_folder, linked as cold_linked,
    truth_rel as cold_truth_rel,
)


# ---------------------------------------------------------------------------
# phase scope: the phase's boundary, read from git (v41)
#
# The review (and a fidelity slice) re-runs the regression checklist only INSIDE the phase's
# boundary -- the product files the phase changed, the surfaces they feed. This command makes
# that boundary a mechanical read instead of a guess: creation commit, base..head range, files.
# Read-only and advisory everywhere: without git it explains itself and exits 0.
# ---------------------------------------------------------------------------

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # `git hash-object -t tree /dev/null`
PRODUCT_PATHSPEC = [".", ":!works", ":!docs"]  # the product: everything but the workflow state and the docs
SCOPE_HINT = ("boundary: these files are what the phase changed; a checklist line whose surface "
              "none of them feed is outside this phase's boundary")


def _find_phase_dir(phase_id: str):
    """`(dir, archived)` for an active or archived phase; SystemExit when neither holds it.

    `require_phase` knows only `active/` on purpose (every state transition is an active-phase
    operation); the boundary of a done, archived phase is still a fair question -- a QA phase
    looks back at it -- so this lookup covers both. In a linked checkout an evicted archive is read whole from
    its read-only cache copy (wf_cold.folder), so a read of it (section, phase scope) prints what it did on disk."""
    if (ACTIVE / phase_id / "phase.json").exists():
        return ACTIVE / phase_id, False
    if cold_linked():
        rel = cold_archived_phase_dir(phase_id)
        found = cold_folder(rel) if rel is not None else None
        if found is None:
            raise SystemExit(f"phase not found (active or archived): {phase_id}")
        return found, True
    hits = []
    if ARCHIVED.exists():
        for d in sorted(ARCHIVED.iterdir()):
            pj = d / "phase.json"
            if not pj.is_file():
                continue
            try:
                if read_json(pj).get("id") == phase_id:
                    hits.append(d)
            except Exception:  # noqa: BLE001 - an unreadable archive entry is skipped, never fatal
                continue
    if hits:
        return hits[-1], True
    raise SystemExit(f"phase not found (active or archived): {phase_id}")


def _phase_creation_commit(phase_id: str, pdir: Path, archived: bool):
    """The sha that added the phase's `phase.json`, or None (uncommitted phase, or a shallow clone).

    Pathspecs are cwd-relative and `_git` runs at the workspace root, so no repo prefix here.
    Archiving is a pure rename, so `--follow` on the archived path walks back to the true
    creation commit; the plain active path is the fallback (git keeps a deleted path's history)."""
    active_rel = f"works/phases/active/{phase_id}/phase.json"
    if not archived:
        out = _git(["log", "--diff-filter=A", "--format=%H", "--", active_rel], check=False).stdout.split()
        return out[0] if out else None  # newest: right even if the id was ever reused
    archived_rel = f"{cold_truth_rel(pdir)}/phase.json"  # an evicted archive's cache copy names its own path
    out = _git(["log", "--follow", "--diff-filter=A", "--format=%H", "--", archived_rel], check=False).stdout.split()
    if not out:
        out = _git(["log", "--diff-filter=A", "--format=%H", "--", active_rel], check=False).stdout.split()
    return out[-1] if out else None  # oldest: the creation, not the archive move


def _default_branch():
    """The default stream's branch: origin/HEAD's target, else a local main/master, else None."""
    proc = _git(["symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], check=False)
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    for cand in ("main", "master"):
        if _branch_exists(cand):
            return cand
    return None


def _diff_product_files(base: str, head: str, cwd=None, pathspec=PRODUCT_PATHSPEC) -> list:
    """`[{status, path[, from]}]` for the product files that differ between two commits."""
    proc = _git(["diff", "--name-status", "--relative", "-M", base, head, "--", *pathspec], cwd=cwd, check=False)
    files = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0][:1]
        if status in ("R", "C") and len(parts) >= 3:
            files.append({"status": status, "path": parts[2], "from": parts[1]})
        else:
            files.append({"status": status, "path": parts[-1]})
    return files


def _status_product_files(cwd=None, pathspec=PRODUCT_PATHSPEC) -> list:
    """`[{status, path}]` for the uncommitted product changes in this checkout (untracked included).
    Porcelain paths are repo-root-relative, so the prefix of the directory measured is stripped."""
    proc = _git(["status", "--porcelain", "--untracked-files=all", "--", *pathspec], cwd=cwd, check=False)
    prefix = _repo_prefix() if cwd is None else _git(["rev-parse", "--show-prefix"], cwd=cwd, check=False).stdout.strip()
    files = []
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        code, path = line[:2], line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if prefix and path.startswith(prefix):
            path = path[len(prefix):]
        status = "A" if code == "??" else (code.strip()[:1] or "M")
        files.append({"status": status, "path": path})
    return files


# ---------------------------------------------------------------------------
# P40: per-repo anchors and the base rule. A nested install's phase range is read from the product
# repo(s) the nested repo never sees: the host (single-repo) or each registered repo (multi-repo).
# ---------------------------------------------------------------------------

NOT_IN_SET = "not in this worktree set"


def _in_worktree_set() -> bool:
    """P40: True when this engine runs inside a parallel set -- HOST_ROOT is a host worktree, not the
    main host checkout (nested only; both resolved, since git may print a symlink-free path)."""
    if HOST_ROOT is None or MAIN_HOST is None:
        return False
    return os.path.realpath(str(HOST_ROOT)) != os.path.realpath(str(MAIN_HOST))


def _phase_repo_path(repo: dict, phase_data: dict):
    """`(path, None)` for where phase `phase_data` reads registered repo `repo`, or `(None, why)` when
    it cannot be read there. THE one resolver every per-repo anchor and scope read goes through. On
    the default stream it is the registry path under the main host checkout (`nested_repo_path`),
    guarded by `_git_work_tree_root` (on a plain dir `git -C` answers for the host). Inside a worktree
    set (P40.S6, S2 §17) it is the set's repo worktree, `HOST_ROOT / path`, when that is its own work
    tree root; otherwise the repo is NOT IN THIS SET and is skipped -- never read from the main
    checkout, whose HEAD and working tree are another stream's. `phase_data` is unused."""
    if _in_worktree_set():
        path = HOST_ROOT / repo["path"]
        if _git_work_tree_root(path):
            return path, None
        return None, f"{NOT_IN_SET} (its main checkout {nested_repo_path(repo)} is another stream's working state)"
    path = nested_repo_path(repo)
    if not path.exists():
        return None, f"{repo['path']}/ is missing from the host"
    if not _git_work_tree_root(path):
        return None, f"{repo['path']}/ is not a git work tree root"
    return path, None


def _repo_current_branch(path: Path):
    """The branch checked out in `path`, or None (detached HEAD, or git cannot say)."""
    proc = _git(["symbolic-ref", "-q", "--short", "HEAD"], cwd=path, check=False)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


# The base rule and its git reads live in wf_record_git (the guard hook calls the same function); the old names stay here.
_is_ancestor = wf_record_git.is_ancestor
_repo_default_branch = wf_record_git.repo_default_branch
resolve_repo_base = wf_record_git.resolve_base


def _freeze_host_review_base(data: dict) -> None:
    """At a passing review: `host_anchors.review_base` = the base rule's answer, written ONLY when it
    differs from `created` (a rebased branch, D35) -- absent means `created`, so a non-rebased phase's
    phase.json is exactly today's. A stale one from an earlier pass is dropped when it no longer differs."""
    anchors = data.get("host_anchors")
    if HOST_ROOT is None or not isinstance(anchors, dict) or not anchors.get("created") or not _git_available(cwd=HOST_ROOT):
        return
    res = resolve_repo_base(HOST_ROOT, anchors["created"], None, "host_anchors.created")
    if res["base"] and res["rule"] in (4, 5) and res["base"] != EMPTY_TREE:
        anchors["review_base"] = res["base"]
    else:
        anchors.pop("review_base", None)


def _freeze_repo_anchors(data: dict) -> None:
    """At a passing review (multi-repo): per repo holding an anchor, `review_pass` = its HEAD and
    `review_base` = what the base rule resolves now, so both ends freeze (after the branch merges and
    is deleted the rule would otherwise drift). A repo that cannot be read keeps its entry as it is."""
    anchors = data.get("repo_anchors")
    if not isinstance(anchors, dict):
        return
    registry = {r["name"]: r for r in nested_repos()}
    for name, entry in anchors.items():
        repo = registry.get(name)
        if repo is None or not isinstance(entry, dict):
            continue
        path, _why = _phase_repo_path(repo, data)
        if path is None:
            continue
        res = resolve_repo_base(path, entry.get("created"), repo.get("default_branch"), f"repo_anchors.{name}.created")
        entry["review_pass"] = _rev_parse("HEAD", cwd=path)
        entry["review_base"] = res["base"] if res["base"] and res["base"] != EMPTY_TREE else None


def _repo_anchor_problems(p: dict, errors: list, warnings: list) -> None:
    """validate's `repo_anchors` rows (multi-repo only): a malformed block or entry is an error,
    mirroring `host_anchors`; an entry naming an unregistered repo is a warning (a downstream phase has no
    `repo_anchors`, so nothing here can fail its `--update`)."""
    anchors = p.get("repo_anchors")
    if not isinstance(anchors, dict):
        errors.append(f"phase {p['id']} has a non-object repo_anchors block: {anchors!r}")
        return
    registered = {r["name"] for r in nested_repos()}
    for name, entry in anchors.items():
        if not isinstance(entry, dict) or set(entry) != set(REPO_ANCHOR_KEYS):
            got = ", ".join(sorted(entry)) if isinstance(entry, dict) else repr(entry)
            errors.append(f"phase {p['id']} has a malformed repo_anchors.{name} ({got}); expected exactly the keys {', '.join(REPO_ANCHOR_KEYS)}")
        else:
            for key in ("created", "review_pass", "review_base"):
                value = entry[key]
                if value is not None and not (isinstance(value, str) and re.fullmatch(r"[0-9a-f]{7,64}", value)):
                    errors.append(f"phase {p['id']} has invalid repo_anchors.{name}.{key} {value!r}; expected a commit sha of {name} or null")
            if entry["branch"] is not None and not isinstance(entry["branch"], str):
                errors.append(f"phase {p['id']} has invalid repo_anchors.{name}.branch {entry['branch']!r}; expected a branch name or null")
        if name not in registered:
            warnings.append(f"phase {p['id']} holds repo_anchors.{name}, but no registered repo is named {name} -- phase scope skips it (re-register it with: {WORKFLOW_CMD} repo add <path> --name {name})")


def _phase_review_commit(phase_id: str, base: str, tip: str):
    """The commit in base..tip that recorded the phase's LAST passing review: the first commit of the
    final run of commits whose phase.json says `review.status == "pass"`.

    A done phase's boundary ends where its review was recorded, not at today's HEAD -- otherwise
    every later commit on the stream would leak into it. P52: a reopened phase (`phase reopen`)
    records `changes_requested` after its first pass and passes again after the fix round, so a
    non-pass record resets the run and the second pass ends the range; a phase passed once reads
    exactly as before. A commit whose phase.json cannot be read (the archive move) never resets it."""
    rng = tip if base == EMPTY_TREE else f"{base}..{tip}"
    proc = _git(["log", "--reverse", "--format=%H", rng, "--", f"works/phases/active/{phase_id}/phase.json"], check=False)
    start = None
    for sha in proc.stdout.split():
        data = _phase_json_at_ref(sha, phase_id)
        if not data:
            continue
        if (data.get("review") or {}).get("status") == "pass":
            start = start or sha
        else:
            start = None
    return start
