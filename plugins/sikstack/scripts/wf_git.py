"""Git-facing commands, their entry point: `worktree start` (`parallel_start`) and the phase branch name. The rest of
the git side sits in flat siblings, each importing only the store's modules and the siblings below it (wf_repo_base
lowest; then wf_repos, wf_scope, wf_pr, wf_pr_rules, wf_pr_sync, wf_pr_record, wf_pr_check, wf_merge, wf_teardown,
wf_worktree_nested, wf_git, wf_reopen, wf_close); the cloud steps of a worktree phase in a linked checkout are
wf_cloud's, reached through SEAMS."""
from __future__ import annotations

import json
import os
from pathlib import Path

from wf_store import NESTED, NESTED_HOST_BRANCH_REQUIRED, NESTED_SET_NEEDS_HOST_BRANCH, ROOT, shown, WORKFLOW_CMD
from wf_model import nested_repos, read_json, slugify, WORKTREES_DIR
from wf_stamp import stamp_works_files, write_json
from wf_ids import all_active_phases, append_event, phase_execution, phase_pinned
from wf_gitio import _branch_exists, _ensure_worktrees_excluded, _git, _git_operation_in_progress, _require_git_repo
from wf_select import current_stream, git_current_branch
from wf_section import rebuild_index_and_state
from wf_phases import require_phase

from wf_worktree_nested import _parallel_start_nested, _parse_set_repo_args


def _phase_branch(phase_id: str, name: str, slug_override=None) -> str:
    """`phase/P<N>-<slug>` -- the stream key every other part of parallel mode reads."""
    slug = slugify(slug_override or name, fallback=phase_id.lower())
    if len(slug) > 40:  # branch names stay short enough to type and to read in `git branch`
        slug = slug[:40].rstrip("_-.") or phase_id.lower()
    return f"phase/{phase_id}-{slug}"


def parallel_start(args: argparse.Namespace) -> None:
    """Move a planned phase into its own worktree: stamp it, commit the stamp, cut branch + worktree.

    One of the engine's few git commits (the stamps here, in `phase reopen` and `worktree add-repo`, and `close`'s
    commit-pass), each deliberate and each `--only` its own paths. The stamp must
    exist on BOTH the default branch (so this stream's pointer skips the phase) and the phase
    branch (so the worktree session claims the stream), and the branch has to be cut from a commit
    that already contains it. Since v43 running here is the default and this command is the
    opt-in: it runs when the operator asks for a worktree (the do-* skills run it on the
    `worktree` mode word, never on their own), or straight from the operator's hand. It does not
    demand a clean tree -- the operator asks for a worktree mid-stride, not at a quiet point:
    `git add -- <paths>` then `git commit --only -- <paths>` makes the one fixed-message commit
    exact whatever else is dirty or staged -- only the phase folder plus the regenerated works/
    files go in, everything else stays behind in this checkout, and the worktree is cut from that
    commit ("start from the latest commit"). Stamping and asking the operator to commit cannot
    achieve that by construction; this can.

    In a nested personal install (P35) the phase gets a worktree PAIR instead -- see
    `_parallel_start_nested`; `--host-branch` is required there and refused at root.
    """
    host_branch = getattr(args, "host_branch", None)
    host_base = getattr(args, "host_base", None)
    repo_args = getattr(args, "repo", None) or []
    repo_base_args = getattr(args, "repo_base", None) or []
    if NESTED is None:
        if host_branch is not None or host_base is not None:
            raise SystemExit("--host-branch and --host-base are for a nested personal install only (they name the host repo's branch and base); "
                             "at root the phase branch is the only branch -- nothing was written")
    else:
        host_branch = (host_branch or "").strip() or None
        if host_branch is None and (repo_args or repo_base_args):
            raise SystemExit(NESTED_SET_NEEDS_HOST_BRANCH)
    set_repos = []
    if repo_args or repo_base_args:  # P40.S6: a worktree set's repos, multi-repo hosts only
        if NESTED is None:
            raise SystemExit("--repo and --repo-base are for a multi-repo host only (a nested install whose registry lists repos); "
                             "at root the phase branch is the only branch -- nothing was written")
        repos = nested_repos()
        if not repos:
            raise SystemExit("--repo and --repo-base are for a multi-repo host only; this nested install registers no repos (the host is the one repo, "
                             f"and the pair is all there is; register repos with {WORKFLOW_CMD} repo add <path>) -- nothing was written")
        set_repos = _parse_set_repo_args(repo_args, repo_base_args, repos)
    pdir = require_phase(args.phase)
    if NESTED is not None and host_branch is None:
        raise SystemExit(NESTED_HOST_BRANCH_REQUIRED)
    data = read_json(pdir / "phase.json")
    if data.get("status") != "planned":
        raise SystemExit(f"phase {args.phase} is {data.get('status')!r}; a phase enters its worktree before it starts (worktree start needs status 'planned') -- a phase already in flight finishes on this stream")
    if phase_pinned(data):
        raise SystemExit(f"phase {args.phase} carries v42's legacy pin to the default stream (execution.mode=default, written by v42's old skip command or phase new --on-main); it was pinned deliberately, so un-pin it by hand: delete the execution block from {shown(pdir)}/phase.json first")
    if data.get("execution") is not None:
        raise SystemExit(f"phase {args.phase} already carries an execution block: {json.dumps(data['execution'], ensure_ascii=False)}")
    _require_git_repo()
    phases = all_active_phases()
    stream = current_stream(phases)
    if stream:
        raise SystemExit(f"this checkout is on parallel stream {stream}; run worktree start from the default stream")
    busy = _git_operation_in_progress()
    if busy:
        raise SystemExit(f"a {busy} is in progress in this checkout; finish or abort it first -- the stamp commit must be an ordinary commit on the default branch")
    branch = _phase_branch(args.phase, data.get("name") or args.phase, args.slug)
    if _branch_exists(branch):
        raise SystemExit(f"branch already exists: {branch} (pass --slug to pick another name)")
    for p in phases:
        execution = phase_execution(p)
        if execution and execution.get("branch") == branch:
            raise SystemExit(f"branch {branch} is already stamped on phase {p['id']}")
    if NESTED is not None:
        _parallel_start_nested(args, pdir, data, branch, host_branch, host_base, set_repos)
        return
    if args.worktree:
        worktree = Path(os.path.abspath(str(Path(args.worktree).expanduser())))
        if not worktree.parent.exists():
            raise SystemExit(f"worktree parent directory does not exist: {worktree.parent}")
    else:
        worktree = ROOT / WORKTREES_DIR / branch.split("/", 1)[1]  # P<N>-<slug>: the branch's own tail
    if worktree.exists():
        raise SystemExit(f"worktree path already exists: {worktree} (pass --worktree to pick another path)")
    # Every guard is above this line. The exclude line is not repo content and is idempotent, so
    # it goes first; the parent is created only for the default home (an override keeps its guard).
    _ensure_worktrees_excluded()
    if not args.worktree:
        worktree.parent.mkdir(parents=True, exist_ok=True)

    # base_branch (P35.S7, additive): the branch the stamp commit lands on, so a worktree checkout's
    # Streams view can read the default stream's row from it.
    data["execution"] = {"mode": "parallel", "branch": branch, "worktree": str(worktree), "base_branch": git_current_branch()}
    write_json(pdir / "phase.json", data)
    append_event("phase_parallel_started", phase=args.phase, branch=branch, worktree=str(worktree))
    rebuild_index_and_state()
    stamp_paths = [str(pdir.relative_to(ROOT)), *stamp_works_files()]
    _git(["add", "--", *stamp_paths])
    _git(["commit", "--only", "-m", f"chore(works): opt {args.phase} into parallel execution", "--", *stamp_paths])
    proc = _git(["worktree", "add", "-b", branch, str(worktree), "HEAD"], check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        raise SystemExit(
            f"git worktree add failed: {detail}\n"
            f"the stamp for {args.phase} is already committed on this branch; fix the cause and finish by hand: "
            f"git worktree add -b {branch} {worktree} HEAD")
    print(f"phase {args.phase} now runs in its own worktree")
    print(f"branch={branch}")
    print(f"worktree={worktree}")
    print(f"stamp committed here: chore(works): opt {args.phase} into parallel execution -- only {shown(pdir)}/ plus the regenerated works/ files "
          f"(a phase not yet committed goes in whole); everything else dirty or staged stayed behind in this checkout, uncommitted")
    print(f"the worktree starts from that commit (HEAD); {WORKTREES_DIR}/ is excluded via the repo's .git/info/exclude")
    print(f"next: enter the worktree in this session (Claude Code: EnterWorktree with path={worktree}) or open a session there, run next, and drive the phase from that checkout")
    print(f"this stream's pointer now skips {args.phase}; after the branch is merged back, run: {WORKFLOW_CMD} worktree teardown {args.phase}")
