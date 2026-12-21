"""The git side's lowest layer: `_find_phase_dir`, the product pathspec, the default branch and the review base (from
wf_record_git), the worktree set test, and the host and repo anchors."""
from __future__ import annotations

import os
import re
from pathlib import Path

from wf_store import HOST_ROOT, REPO_ANCHOR_KEYS, WORKFLOW_CMD
from wf_model import _git_work_tree_root, ACTIVE, ARCHIVED, MAIN_HOST, nested_repo_path, nested_repos, read_json
from wf_ids import phase_execution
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


def _phase_owns_repo(phase_data: dict, name: str) -> bool:
    """True when `phase_data` already owns repo `name` via a recorded PR branch or a frozen review
    anchor (`review_pass` or `review_base`), as opposed to an untouched `phase new` default."""
    if not isinstance(phase_data, dict):
        return False
    pr = phase_data.get("pr")
    branches = pr.get("branches") if isinstance(pr, dict) else None
    if isinstance(branches, list) and any(isinstance(b, dict) and b.get("repo") == name for b in branches):
        return True
    anchors = phase_data.get("repo_anchors")
    entry = anchors.get(name) if isinstance(anchors, dict) else None
    return isinstance(entry, dict) and bool(entry.get("review_pass") or entry.get("review_base"))


def _active_set_repos(phase_data: dict) -> dict:
    """`execution.repos` when `phase_data` carries a live nested worktree execution (`execution.host_worktree`), else {}."""
    execution = phase_execution(phase_data)
    if execution and isinstance(execution.get("host_worktree"), str) and execution["host_worktree"]:
        repos = execution.get("repos")
        return repos if isinstance(repos, dict) else {}
    return {}


def _phase_repo_path(repo: dict, phase_data: dict):
    """`(path, None)` for where phase `phase_data`'s live working checkout of registered repo `repo`
    lives, or `(None, why)` when it cannot be read there. Strictly isolated: inside a worktree set
    (P40.S6, S2 §17) it is the set's repo worktree (`HOST_ROOT / path`) when that is its own work
    tree root, else missing when `phase_data`'s active execution at `HOST_ROOT` lists `repo` in
    `execution.repos`, else NOT IN THIS SET. On the default stream, when `phase_data` carries an active
    nested worktree execution (`execution.host_worktree`), it honors `execution.repos` strictly: an
    out-of-set repo is NOT IN THIS SET and an in-set repo whose worktree directory is missing on disk
    returns `(None, why)` -- NEVER falling back to `nested_repo_path(repo)`, whose HEAD and working
    tree are another stream's. For any non-worktree or torn-down phase it is `nested_repo_path`,
    guarded by `_git_work_tree_root` (on a plain dir `git -C` answers for the host)."""
    if _in_worktree_set():
        path = HOST_ROOT / repo["path"]
        if _git_work_tree_root(path):
            return path, None
        execution = phase_execution(phase_data)
        set_repos = _active_set_repos(phase_data)
        if (execution and isinstance(execution.get("host_worktree"), str)
                and os.path.realpath(execution["host_worktree"]) == os.path.realpath(str(HOST_ROOT))
                and isinstance(set_repos.get(repo["name"]), dict)):
            return None, f"{repo['path']}/ worktree {path} is missing"
        return None, f"{NOT_IN_SET} (its main checkout {nested_repo_path(repo)} is another stream's working state)"
    execution = phase_execution(phase_data)
    if execution and isinstance(execution.get("host_worktree"), str) and execution["host_worktree"]:
        set_repos = _active_set_repos(phase_data)
        entry = set_repos.get(repo["name"])
        if not isinstance(entry, dict):
            return None, f"{NOT_IN_SET} (its main checkout {nested_repo_path(repo)} is another stream's working state)"
        wt = entry.get("worktree")
        if isinstance(wt, str) and wt:
            path = Path(wt)
            if _git_work_tree_root(path):
                return path, None
        return None, f"{repo['path']}/ worktree {wt!r} is missing"
    path = nested_repo_path(repo)
    if not path.exists():
        return None, f"{repo['path']}/ is missing from the host"
    if not _git_work_tree_root(path):
        return None, f"{repo['path']}/ is not a git work tree root"
    return path, None


def _phase_repo_store(repo: dict, phase_data: dict):
    """`(path, None)` for a git checkout sharing `repo`'s object store, refs and common git dir, or
    `(None, why)`. Prefers the live working checkout (`_phase_repo_path`); when that is absent
    because `repo` is outside the active worktree set or its in-set worktree folder was removed,
    falls back to the main checkout (`nested_repo_path`, resolved via `MAIN_HOST` even inside
    `_in_worktree_set()`) whenever `phase_data` owns `repo` or lists it in active `execution.repos`.
    For shared-store / named-ref callers only -- never read `HEAD` or working-tree status or mutate
    the checkout's branch or files."""
    path, why = _phase_repo_path(repo, phase_data)
    if path is not None:
        return path, None
    set_repos = _active_set_repos(phase_data)
    if _phase_owns_repo(phase_data, repo["name"]) or isinstance(set_repos.get(repo["name"]), dict):
        main = nested_repo_path(repo)
        if _git_work_tree_root(main):
            return main, None
    return None, why


_STORE_HEAD_REFS = (
    "HEAD", "ORIG_HEAD", "MERGE_HEAD", "MERGE_AUTOSTASH", "CHERRY_PICK_HEAD", "REVERT_HEAD",
    "FETCH_HEAD", "BISECT_HEAD", "BISECT_EXPECTED_REV", "BISECT_START", "AUTO_MERGE", "REBASE_HEAD",
)
_STORE_SHARED_PREFIXES = ("refs/heads/", "refs/remotes/", "refs/tags/")
_PER_WT_PREFIXES = ("refs/worktree/", "refs/bisect/", "refs/rewritten/")
_STORE_REF_SPLIT = re.compile(r"[~^:]|@\{")
_STORE_TRACK_RE = re.compile(r"^@\{(u|upstream|push)\}(.*)$", re.I)
_STORE_REFLOG_RE = re.compile(r"^@\{[^}]*\}(.*)$")
_LOOSE_REF_HEAD = re.compile(rb"(?:ref:|[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?(?:[\r\n\t]|$))")


def _loose_ref_path(cand: str, store_path: Path) -> Path | None:
    """Loose-ref file path for `cand` matching Git's `refs.c:files_ref_path` / `is_per_worktree_ref` layout."""
    if not cand or ".." in cand or cand.startswith("/") or "\\" in cand or "\x00" in cand:
        return None
    if cand.startswith("main-worktree/"):
        rel = cand[len("main-worktree/"):]
        if not rel or ("/" in rel and not rel.startswith(_PER_WT_PREFIXES)):
            return None
        flag = "--git-common-dir"
    elif "/" not in cand or cand.startswith(_PER_WT_PREFIXES):
        rel, flag = cand, "--git-dir"
    else:
        rel, flag = cand, "--git-common-dir"
    gp = _git(["rev-parse", flag], cwd=store_path, check=False)
    if gp.returncode != 0 or not gp.stdout.strip():
        return None
    gdir = Path(gp.stdout.strip())
    return (gdir if gdir.is_absolute() else (store_path / gdir).resolve()) / rel


def _read_symref_hop(cur: str, store_path: Path) -> str | None:
    """Single non-recursive symref hop for `cur`, or None when `cur` is not a symbolic ref."""
    if not cur or cur.startswith("-"):
        return None
    proc = _git(["symbolic-ref", "--no-recurse", "-q", cur], cwd=store_path, check=False)
    if proc.returncode == 0:
        return proc.stdout.strip() or None
    if proc.returncode != 129:
        return None
    # Fallback for Git < 2.36 (files backend only; packed-refs never holds symrefs).
    target = _loose_ref_path(cur, store_path)
    try:
        if target is None or not target.is_file():
            return None
        with target.open("rb") as fh:
            line = fh.readline(4096)
    except OSError:
        return None
    if not line.startswith(b"ref:"):
        return None
    return line[4:].strip().decode("utf-8", "surrogateescape") or None


def _exact_ref_exists(cand: str, store_path: Path) -> bool:
    """True when Git's ref store holds an exact ref/symref/loose-ref at `cand` (files & reftable)."""
    if not cand or cand.startswith("-"):
        return False
    proc = _git(["show-ref", "--exists", "--", cand], cwd=store_path, check=False)
    if proc.returncode != 129:
        return proc.returncode == 0
    # Fallback for Git < 2.43 (files backend only; `show-ref --exists` arrived in Git 2.43).
    if _git(["show-ref", "--verify", "-q", "--", cand], cwd=store_path, check=False).returncode == 0:
        return True
    if _read_symref_hop(cand, store_path) is not None:
        return True
    target = _loose_ref_path(cand, store_path)
    try:
        if target is None or not target.is_file():
            return False
        with target.open("rb") as fh:
            return bool(_LOOSE_REF_HEAD.match(fh.readline(256)))
    except OSError:
        return False


def _symref_chain_shared(cand: str, store_path: Path) -> bool | None:
    """`True` when `cand` resolves within `_STORE_SHARED_PREFIXES`, `False` when any symref hop leaves them,
    or `None` when `cand` is a dangling/cyclic symref within them (which Git skips in its 6-rule lookup)."""
    cur, seen = cand, set()
    while cur not in seen:
        seen.add(cur)
        if not cur.startswith(_STORE_SHARED_PREFIXES):
            return False
        nxt = _read_symref_hop(cur, store_path)
        if nxt is None:
            if cur == cand:
                return True
            return True if _git(["show-ref", "--verify", "-q", "--", cur], cwd=store_path, check=False).returncode == 0 else None
        cur = nxt
    return None


def _resolve_store_ref(ref: str, store_path: Path, _depth: int = 0) -> tuple[str | None, bool]:
    """`(sha, refused_per_worktree)` for a `--head`/`--base` ref read through a shared git store (`store_only`).
    Walks Git's exact 6-rule `gitrevisions(7)` ref-precedence table via `_exact_ref_exists` and verifies symref
    chains via `_symref_chain_shared`: accepts only verified shared refs (`refs/heads/*`, `refs/remotes/*`,
    `refs/tags/*`), validated `@{u}`/`@{upstream}`/`@{push}`/`@{...}` targets, and raw hex commit SHAs.
    Any `@`/per-worktree/non-shared ref returns `(None, True)`."""
    if _depth > 8:
        return None, True
    if not ref:
        return None, False
    m = _STORE_REF_SPLIT.search(ref)
    base, suffix = (ref[:m.start()], ref[m.start():]) if m else (ref, "")
    if base == "@" or ref.startswith("@{"):
        return None, True
    if not base:
        return None, bool(_rev_parse(ref, cwd=store_path))
    if base.startswith("-"):
        return None, False
    if not base.startswith(_STORE_SHARED_PREFIXES) and base.upper() in _STORE_HEAD_REFS:
        return None, True
    m_track = _STORE_TRACK_RE.match(suffix)
    if m_track:
        cand = f"refs/heads/{base}"
        if not _exact_ref_exists(cand, store_path):
            return None, False
        shared = _symref_chain_shared(cand, store_path)
        if shared is False:
            return None, True
        if shared is not True:
            return None, False
        kind = "push" if m_track.group(1).lower() == "push" else "upstream"
        target = _git(["for-each-ref", f"--format=%({kind})", cand], cwd=store_path, check=False).stdout.strip()
        if not target:
            return None, False
        up_rem = _git(["config", "--get", "--", f"branch.{base}.remote"], cwd=store_path, check=False).stdout.strip()
        if kind == "upstream":
            uses_local = up_rem == "."
        else:
            push_def = _git(["config", "--get", "--", "push.default"], cwd=store_path, check=False).stdout.strip().lower()
            push_rem = next((v for k in (f"branch.{base}.pushRemote", "remote.pushDefault")
                             if (v := _git(["config", "--get", "--", k], cwd=store_path, check=False).stdout.strip())), up_rem)
            uses_local = push_rem == "." or (up_rem == "." and push_def in ("upstream", "tracking"))
        if uses_local:
            for mg in _git(["config", "--get-all", "--", f"branch.{base}.merge"], cwd=store_path, check=False).stdout.splitlines():
                mg = mg.strip()
                if mg and _resolve_store_ref(mg, store_path, _depth + 1)[1]:
                    return None, True
        rest = m_track.group(2)
        if _STORE_TRACK_RE.match(rest):
            return None, False
        res = _resolve_store_ref(f"{target}{rest}", store_path, _depth + 1)
        if res[1]:
            return None, True
        return (_rev_parse(ref, cwd=store_path), False) if res[0] else (None, False)
    m_log = _STORE_REFLOG_RE.match(suffix)
    if not m_log and "@{" in suffix:
        return None, bool(_rev_parse(ref, cwd=store_path))
    for cand in (
        base,
        f"refs/{base}",
        f"refs/tags/{base}",
        f"refs/heads/{base}",
        f"refs/remotes/{base}",
        f"refs/remotes/{base}/HEAD",
    ):
        if _exact_ref_exists(cand, store_path):
            if not cand.startswith(_STORE_SHARED_PREFIXES):
                return None, True
            shared = _symref_chain_shared(cand, store_path)
            if shared is False:
                return None, True
            if shared is True:
                if m_log:
                    if _git(["reflog", "exists", cand], cwd=store_path, check=False).returncode != 0:
                        continue
                    rest = m_log.group(1)
                    if "@{" not in rest:
                        return _rev_parse(f"{cand}{suffix}", cwd=store_path), False
                    head_sha = _rev_parse(f"{cand}{suffix[:m_log.start(1)]}", cwd=store_path)
                    if not head_sha:
                        return None, False
                    return _resolve_store_ref(f"{head_sha}{rest}", store_path, _depth + 1)
                return _rev_parse(f"{cand}{suffix}", cwd=store_path), False
    if not suffix.startswith("@{") and "@{" not in suffix and re.fullmatch(r"[0-9a-fA-F]{4,64}", base):
        return _rev_parse(ref, cwd=store_path), False
    return None, bool(_rev_parse(ref, cwd=store_path))


def _store_branch_tip(store_path: Path, set_entry) -> tuple:
    """`(branch_now, head, tip_ref)` for an in-set repo read through its shared git store (`store_path`) when its
    worktree folder is missing on disk: resolves only explicit named refs (`refs/heads/<branch>` or
    `refs/remotes/origin/<branch>`), NEVER `HEAD` of `store_path`, and returns a resolvable `tip_ref` (or None) that
    `_resolve_store_ref` accepts."""
    branch_now = set_entry.get("branch") if isinstance(set_entry, dict) and isinstance(set_entry.get("branch"), str) and set_entry.get("branch") else None
    head = tip_ref = None
    if branch_now and store_path is not None:
        head = _rev_parse(f"refs/heads/{branch_now}", cwd=store_path)
        if head:
            tip_ref = branch_now if (_resolve_store_ref(branch_now, store_path) == (head, False) and _rev_parse(branch_now, cwd=store_path) == head) else f"refs/heads/{branch_now}"
        else:
            head = _rev_parse(f"refs/remotes/origin/{branch_now}", cwd=store_path)
            if head:
                short = f"origin/{branch_now}"
                tip_ref = short if (_resolve_store_ref(short, store_path) == (head, False) and _rev_parse(short, cwd=store_path) == head) else f"refs/remotes/origin/{branch_now}"
    return branch_now, head, tip_ref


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
    is deleted the rule would otherwise drift). An untouched out-of-set repo (neither already frozen
    nor holding a recorded PR branch) is dropped from `repo_anchors` so post-teardown scope reads
    never attribute another stream's commits to this phase; an already-owned out-of-set repo keeps
    its frozen anchor intact across partial reopens. Any other repo that cannot be read keeps its
    entry as it is."""
    anchors = data.get("repo_anchors")
    if not isinstance(anchors, dict):
        return
    registry = {r["name"]: r for r in nested_repos()}
    for name in list(anchors):
        entry = anchors[name]
        repo = registry.get(name)
        if repo is None or not isinstance(entry, dict):
            continue
        path, why = _phase_repo_path(repo, data)
        if path is None:
            if why and why.startswith(NOT_IN_SET):
                if not _phase_owns_repo(data, name):
                    anchors.pop(name, None)
                continue
            set_entry = _active_set_repos(data).get(name)
            store_path, _ = _phase_repo_store(repo, data)
            if store_path is None or not isinstance(set_entry, dict):
                continue
            branch_now, head, _ = _store_branch_tip(store_path, set_entry)
            if not head:
                continue
            res = resolve_repo_base(store_path, entry.get("created"), repo.get("default_branch"),
                                    f"repo_anchors.{name}.created", branch=branch_now, head=head)
            entry["review_pass"] = head
            entry["review_base"] = res["base"] if res["base"] and res["base"] != EMPTY_TREE else None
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
