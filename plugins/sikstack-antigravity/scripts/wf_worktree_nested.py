"""A worktree set's planning (`--repo` / `--repo-base`: the host base, the set-repo plan and its stamp) and the nested
start, `_parallel_start_nested` (the host worktree beside the workspace's)."""
from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from wf_store import HOST_ROOT, REPO_ANCHOR_KEYS, ROOT, shown, WORKFLOW_CMD
from wf_model import _git_work_tree_root, nested_repo_path, nested_repos, now_iso, WORKS, WORKTREES_DIR
from wf_stamp import stamp_works_files, write_json
from wf_ids import append_event
from wf_gitio import (
    _ensure_worktrees_excluded, _git, _git_available, _git_operation_in_progress, _rev_parse, _worktree_entries,
)
from wf_select import git_current_branch
from wf_section import rebuild_index_and_state
from wf_phases import _with_host_anchors, _with_repo_anchors
from wf_cold import linked as cold_linked


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cloud_checkout": (
        'cloud_phase_checkout_join', 'cloud_push_now', 'cloud_session_checkout', 'cloud_snapshot',
    ),
}


def _resolve_host_base(host: Path, explicit):
    """`(ref, sha)` for the host worktree's base (P35, Decision 19), resolved inside the host repo
    with no fetch: `--host-base` when given; else `origin/HEAD`'s target, else `init.defaultBranch`
    when that branch exists locally, else a local `main`, then `master`. Refuses (nothing written)
    when nothing resolves to a commit."""
    def local_branch(name):
        return bool(name) and _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{name}"], cwd=host, check=False).returncode == 0

    if explicit is not None:
        ref = explicit.strip()
        sha = _rev_parse(ref, cwd=host) if ref else None
        if not sha:
            raise SystemExit(f"--host-base {explicit!r} does not resolve to a commit in the host repo {host} "
                             f"(the engine never fetches: fetch first if the ref is remote) -- nothing was written")
        return ref, sha
    ref = None
    proc = _git(["symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], cwd=host, check=False)
    if proc.returncode == 0 and proc.stdout.strip():
        ref = proc.stdout.strip()
    if ref is None:
        configured = _git(["config", "--get", "init.defaultBranch"], cwd=host, check=False).stdout.strip()
        if local_branch(configured):
            ref = configured
    if ref is None:
        ref = next((cand for cand in ("main", "master") if local_branch(cand)), None)
    sha = _rev_parse(ref, cwd=host) if ref else None
    if not sha:
        tried = f"{ref!r} does not resolve to a commit" if ref else "no origin/HEAD, no local init.defaultBranch, main or master"
        raise SystemExit(f"cannot resolve the host's default branch for the host worktree's base ({tried}); "
                         f"pass --host-base <ref> (e.g. --host-base HEAD, or another phase's host branch to stack on it) -- nothing was written")
    return ref, sha


def _parse_set_repo_args(repo_args: list, base_args: list, repos: list) -> list:
    """`worktree start --repo <name>=<branch> ... --repo-base <name>=<ref> ...` (P40.S6, S2 §15) ->
    `[(registry entry, branch, base ref or None)]` in `--repo` order. Refuses, nothing written: a
    malformed value (the branch is required: the engine never invents a name), a name the registry
    does not list, a duplicate `--repo` or `--repo-base`, a `--repo-base` naming no `--repo`."""
    refused = "worktree start: refused -- nothing was written"
    registry = {r["name"]: r for r in repos}
    wanted = {}
    for raw in repo_args:
        name, sep, value = raw.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not name or not value:
            raise SystemExit(f"{refused}: --repo {raw!r} needs the form <name>=<branch>; the branch is required -- name it by that repo's "
                             f"convention ({WORKFLOW_CMD} repo convention --repo <name>) and let the operator confirm it")
        if name not in registry:
            raise SystemExit(f"{refused}: no registered repo is named {name} (registered: {', '.join(registry)})")
        if name in wanted:
            raise SystemExit(f"{refused}: --repo {name} is given twice (one branch per repo)")
        wanted[name] = value
    bases = {}
    for raw in base_args:
        name, sep, value = raw.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not name or not value:
            raise SystemExit(f"{refused}: --repo-base {raw!r} needs the form <name>=<ref>")
        if name not in wanted:
            raise SystemExit(f"{refused}: --repo-base {name}={value} names a repo not given with --repo (add --repo {name}=<branch>)")
        if name in bases:
            raise SystemExit(f"{refused}: --repo-base {name} is given twice")
        bases[name] = value
    return [(registry[name], value, bases.get(name)) for name, value in wanted.items()]


def _set_repo_plan(repo: dict, branch: str, base_arg, host: Path, host_wt: Path, adopt: bool = False, single_base: bool = False):
    """One repo of a worktree set, checked and planned (P40.S6, S2 §15): `(plan, [])`, or `(None,
    problems)` -- every problem for this repo, so the caller can print one combined refusal before it
    writes anything. Each `git -C` runs against the repo's MAIN checkout (`nested_repo_path`), behind
    `_git_work_tree_root`. The guards: a valid branch name; the branch checked out nowhere; the base
    resolving locally (`base_arg`, else the registry's `default_branch` as `refs/heads/<D>`; never
    fetched); the target `<host_wt>/<path>` absent and not registered; `<path>/` ignored by the host
    (else the worktree shows as untracked in the host worktree and blocks its removal). Reuse is the
    host branch's (P35 Decision 22): an existing branch checked out nowhere is reused, anchored at
    merge-base(base, branch). `plan` is what `_stamp_set_repo` stamps and the worktree step runs.
    Shared with `worktree add-repo` (S7), which passes the live host worktree as both `host` and
    `host_wt` and `single_base` (its `--repo-base REF` names no repo). With `adopt` (S7, OQ3) the
    target must instead be an EXISTING worktree of this repo, its own work tree root, on `branch`
    (not detached); the branch may be held by no OTHER worktree; `branch_created` is False (the
    branch is the operator's, teardown keeps it) and the anchor is merge-base(base, branch)."""
    name, rel = repo["name"], repo["path"]
    main = nested_repo_path(repo)
    target = host_wt / rel
    label = f"repo {name}"

    def base_flag(ref):
        return f"--repo-base {ref}" if single_base else f"--repo-base {name}={ref}"
    if not _git_work_tree_root(main):
        return None, [f"{label}: its main checkout {main} is not a git work tree root (missing, or a plain directory); fix the registry "
                      f"({WORKFLOW_CMD} repo list) first"]
    problems = []
    if branch.startswith("-") or _git(["check-ref-format", "--branch", branch], cwd=main, check=False).returncode != 0:
        problems.append(f"{label}: --repo {name}={branch}: {branch!r} is not a valid branch name in {name}")
        branch_ok = False
    else:
        branch_ok = True
    entries = _worktree_entries(cwd=main)
    target_real = os.path.realpath(str(target))
    if branch_ok:
        # --adopt: the adopted worktree itself holds the branch; only ANOTHER holder is refused
        holder = next((path for path, ref in entries if ref == f"refs/heads/{branch}" and not (adopt and os.path.realpath(path) == target_real)), None)
        if holder:
            problems.append(f"{label}: branch {branch} is checked out in {holder}; a branch lives in one worktree at a time, so pick another "
                            f"branch or switch that checkout off it")
    if adopt:
        problems += _adopt_target_problems(label, name, main, target, branch, entries)
    elif os.path.lexists(str(target)):
        problems.append(f"{label}: the target path {target} already exists")
    elif target_real in {os.path.realpath(path) for path, _ref in entries}:
        problems.append(f"{label}: {target} is still registered as a git worktree of {name} (a stale entry); run git -C {main} worktree prune first")
    if _git(["check-ignore", "-q", f"{rel}/"], cwd=host, check=False).returncode != 0:
        problems.append(f"{label}: {rel}/ is not ignored by the host, so its worktree would show as untracked in the host worktree and block "
                        f"that worktree's removal; add /{rel}/ to the host's .git/info/exclude")
    default = repo.get("default_branch")
    if base_arg is not None:
        base, base_from = base_arg, "repo-base"
        base_sha = _rev_parse(base_arg, cwd=main)
        if not base_sha:
            problems.append(f"{label}: {base_flag(base_arg)} does not resolve to a commit in {name} (the engine never fetches: fetch first if the ref is remote)")
    elif default:
        base, base_from = default, "default"
        base_sha = _rev_parse(f"refs/heads/{default}", cwd=main)
        if not base_sha:
            problems.append(f"{label}: its default_branch {default} is not a local branch in {main} (the engine never fetches); create or fetch it there, "
                            f"or pass {base_flag('<ref>')}")
    else:
        base, base_from, base_sha = None, None, None
        problems.append(f"{label}: no {base_flag('<ref>')} and no default_branch in the registry; pass {base_flag('<ref>')}")
    branch_exists = branch_ok and _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=main, check=False).returncode == 0
    branch_created = False if adopt else not branch_exists
    if adopt and not branch_exists and not problems:
        problems.append(f"{label}: --adopt: branch {branch} has no commit yet in {name}; commit on it first (an adopted branch is anchored at its merge-base with the base)")
    anchor = base_sha
    if base_sha and branch_exists and not branch_created:
        proc = _git(["merge-base", base_sha, f"refs/heads/{branch}"], cwd=main, check=False)
        anchor = proc.stdout.strip()
        if proc.returncode != 0 or not anchor:
            problems.append(f"{label}: branch {branch} shares no history with the base {base} ({base_sha}); pass another {base_flag('<ref>')}")
    if problems:
        return None, problems
    return {"name": name, "path": rel, "main": main, "target": target, "branch": branch, "base": base, "base_sha": base_sha,
            "base_from": base_from, "branch_created": branch_created, "anchor": anchor, "adopted": adopt}, []


def _adopt_target_problems(label: str, name: str, main: Path, target: Path, branch: str, entries: list) -> list:
    """`worktree add-repo --adopt`'s target rows (P40.S7, S2 §15 and §25): `<host-wt>/<path>` must
    exist, be its own work tree root (`git -C` on a plain dir answers for the host worktree), be one
    of the repo's registered worktrees (`git -C <main> worktree list --porcelain`), and have its HEAD
    on `branch`. One row for the first that fails: each later check presumes the earlier ones."""
    hint = f"--adopt stamps a worktree of {name} that already sits there"
    if not os.path.lexists(str(target)):
        return [f"{label}: --adopt: the target {target} does not exist; {hint} (drop --adopt to cut a new one)"]
    if not _git_work_tree_root(target):
        return [f"{label}: --adopt: {target} is not a git work tree root (a plain directory, or inside another repo); {hint}"]
    ref = next((ref for path, ref in entries if os.path.realpath(path) == os.path.realpath(str(target))), False)
    if ref is False:
        return [f"{label}: --adopt: {target} is a git work tree, but not a worktree of {name} (git -C {main} worktree list does not list it); {hint}"]
    if ref is None:
        return [f"{label}: --adopt: {target} has a detached HEAD; check out {branch} there first (git -C {target} switch {branch})"]
    if ref != f"refs/heads/{branch}":
        on = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref
        return [f"{label}: --adopt: {target} is on {on}, not {branch}; adopt it as --repo {name}={on}, or check out {branch} there first"]
    return []


def _stamp_set_repo(data: dict, plan: dict) -> dict:
    """Stamp one planned repo into phase `data` (P40.S6, S2 §18): `execution.repos.<name>` = {worktree,
    branch, base, base_sha, branch_created}, and the re-stamped `repo_anchors.<name>`: `created` = the
    plan's anchor (the base for a created branch, merge-base(base, branch) for a reused one), `branch`
    = the branch, the review keys kept. `data["execution"]` must already exist. THE one stamp writer,
    shared by `worktree start --repo` and `worktree add-repo` (S7)."""
    execution = data["execution"]
    repos = execution.get("repos") if isinstance(execution.get("repos"), dict) else {}
    repos[plan["name"]] = {"worktree": str(plan["target"]), "branch": plan["branch"], "base": plan["base"],
                           "base_sha": plan["base_sha"], "branch_created": plan["branch_created"]}
    execution["repos"] = repos
    anchors = data.get("repo_anchors") if isinstance(data.get("repo_anchors"), dict) else {}
    prev = anchors.get(plan["name"]) if isinstance(anchors.get(plan["name"]), dict) else {}
    entry = {key: prev.get(key) for key in REPO_ANCHOR_KEYS}
    entry.update(created=plan["anchor"], branch=plan["branch"])
    return _with_repo_anchors(data, {plan["name"]: entry})


def _set_repo_add_cmd(plan: dict) -> list:
    """The `git -C <main> worktree add ...` that cuts one planned repo's worktree."""
    add = (["worktree", "add", "-b", plan["branch"], str(plan["target"]), plan["base_sha"]] if plan["branch_created"]
           else ["worktree", "add", str(plan["target"]), plan["branch"]])
    return ["git", "-C", str(plan["main"]), *add]


def _set_repo_line(plan: dict, by: str = "worktree start") -> str:
    """worktree start's (and worktree add-repo's, `by`) one output line for a repo of the set."""
    if plan.get("adopted"):  # P40.S7: --adopt
        how = "adopted: the operator's own worktree and branch, branch_created=false, so teardown keeps the branch"
        anchor = "merge-base of the base and the adopted branch"
    else:
        how = f"created by {by}" if plan["branch_created"] else "reused: it existed and was not checked out"
        anchor = "the base" if plan["branch_created"] else "merge-base of the base and the reused branch"
    src = ("--repo-base" if plan["base_from"] == "repo-base"
           else f"local -- fetch in {plan['name']} first if your custom branches from a fresh default")
    return (f"repo {plan['name']}: worktree={plan['target']} branch={plan['branch']} ({how}) base={plan['base']} ({plan['base_sha']}, {src}) "
            f"repo_anchors.{plan['name']}.created={plan['anchor']} ({anchor})")


def _parallel_start_nested(args: argparse.Namespace, pdir: Path, data: dict, branch: str, host_branch, host_base_arg, set_repos=(),
                           on_stamp=None, stamp_message=None) -> tuple:
    """`worktree start` in a nested personal install (P35): a host worktree with the nested worktree inside.

    The pair is `<host>/.claude/worktrees/P<N>-<slug>` on `host_branch` (the operator names it, by the
    host's custom), with `<host-wt>/workflow` on `phase/P<N>-<slug>` in the nested repo, which owns the
    state and the stream key. Order (P35.S2 (a)): every guard first; the host's common exclude; the
    execution block plus the re-stamped `host_anchors.created`, rebuilt; the nested stamp commit; the
    host worktree; the nested worktree; the copied `CLAUDE.local.md`. Nothing is ever created under
    `<host-wt>/.claude/` (Claude Code reads skills, agents and settings.local.json through from the main
    checkout), and nothing is fetched. A failure after the stamp commit prints the exact remaining
    commands. `execution.worktree` is the NESTED worktree, so removal stays in the repo that owns it.

    P40.S6: on a multi-repo host, `set_repos` (`[(registry entry, branch, base ref)]` from `--repo` /
    `--repo-base`) makes the pair a SET: every repo's guards run after the host's, in one combined
    refusal; the stamp adds `execution.repos` and re-stamps each named repo's `repo_anchors` through
    `_stamp_set_repo`; each repo worktree is cut at `<host-wt>/<path>` after the nested worktree.
    Without `set_repos` every step and line is exactly the pair's.

    P52 (`phase reopen`): `on_stamp(data, host_wt, nested_wt)` runs once every guard has passed and
    before the stamp is written, so a reopen's verdict lands in the same stamp commit; `stamp_message`
    replaces the commit subject.
    Returns `(host_wt, nested_wt)`."""
    host = HOST_ROOT
    if host is None or not _git_available(cwd=host):
        raise SystemExit(f"the nested install's host {host} is not a git work tree; worktree start cuts a host worktree, so it needs one -- nothing was written")
    busy = _git_operation_in_progress(cwd=host)
    if busy:
        raise SystemExit(f"a {busy} is in progress in the host checkout {host}; finish or abort it first -- nothing was written")
    if (host_branch.startswith("-") or _git(["check-ref-format", "--branch", host_branch], cwd=host, check=False).returncode != 0):
        raise SystemExit(f"--host-branch {host_branch!r} is not a valid branch name in the host repo -- nothing was written")
    host_entries = _worktree_entries(cwd=host)
    holder = next((path for path, ref in host_entries if ref == f"refs/heads/{host_branch}"), None)
    if holder:
        raise SystemExit(f"host branch {host_branch} is checked out in {holder}; a branch lives in one worktree at a time, so pick another --host-branch "
                         f"or switch that checkout off it -- nothing was written")
    host_branch_created = _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{host_branch}"], cwd=host, check=False).returncode != 0
    rel = Path(os.path.relpath(ROOT, host))
    if args.worktree:
        host_wt = Path(os.path.abspath(str(Path(args.worktree).expanduser())))
        if not host_wt.parent.exists():
            raise SystemExit(f"worktree parent directory does not exist: {host_wt.parent}")
    else:
        host_wt = host / WORKTREES_DIR / branch.split("/", 1)[1]  # P<N>-<slug>: the phase branch's own tail
    nested_wt = host_wt / rel
    if host_wt.exists():
        raise SystemExit(f"host worktree path already exists: {host_wt} (pass --slug or --worktree to pick another path) -- nothing was written")
    registered = {os.path.realpath(path) for path, _ref in host_entries} | {os.path.realpath(path) for path, _ref in _worktree_entries()}
    for path in (host_wt, nested_wt):
        if os.path.realpath(str(path)) in registered:
            raise SystemExit(f"{path} is still registered as a git worktree (a stale entry); run `git worktree prune` in that repo first -- nothing was written")
    base_ref, base_sha = _resolve_host_base(host, host_base_arg)
    if host_branch_created:
        anchor = base_sha
    else:
        proc = _git(["merge-base", base_sha, f"refs/heads/{host_branch}"], cwd=host, check=False)
        anchor = proc.stdout.strip()
        if proc.returncode != 0 or not anchor:
            raise SystemExit(f"host branch {host_branch} shares no history with the base {base_ref} ({base_sha}); pass another --host-base -- nothing was written")
    base_branch = git_current_branch()
    plans, problems = [], []
    for repo, repo_branch, repo_base in set_repos:  # P40.S6: every repo's guards, one combined refusal
        plan, repo_problems = _set_repo_plan(repo, repo_branch, repo_base, host, host_wt)
        problems += repo_problems
        if plan:
            plans.append(plan)
    if problems:
        raise SystemExit(f"worktree start {args.phase} refused -- nothing was written:\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(problems, 1)))

    # 0.14.0: in a linked checkout the stamp goes to sikstack instead of a workflow commit, and leases the phase to
    # its own checkout (`<this checkout's id>.<phase id>`), which the nested worktree becomes once the cut is done.
    cloud = cold_linked()
    child = f"{cloud_session_checkout()}.{data.get('id') or args.phase}" if cloud else None
    restore, pfolder = {}, pdir.relative_to(ROOT).as_posix()
    if cloud:  # all the stamp (and a reopen's verdict) changes, as found: put back if another checkout takes it first (409)
        restore = cloud_snapshot([pfolder], [(WORKS / "events.jsonl").relative_to(ROOT).as_posix()])

    # Every guard is above this line. The exclude line is not repo content and is idempotent.
    _ensure_worktrees_excluded(cwd=host)
    if not args.worktree:
        host_wt.parent.mkdir(parents=True, exist_ok=True)
    if on_stamp is not None:  # P52: phase reopen's verdict, in the same stamp commit
        on_stamp(data, host_wt, nested_wt)
    data["execution"] = {
        "mode": "parallel", "branch": branch, "worktree": str(nested_wt),
        "host_worktree": str(host_wt), "host_branch": host_branch, "host_base": base_ref, "host_base_sha": base_sha,
        "host_branch_created": host_branch_created, "base_branch": base_branch,
    }
    if cloud:
        data["execution"]["lease"] = {"checkout": child, "at": now_iso()}
    # phase scope's base must be where the host worktree starts, not the host HEAD at phase new
    # (P35.S2 (f)); stamped before the commit so both branches carry it.
    data = _with_host_anchors(data, {"created": anchor})
    for plan in plans:  # P40.S6: execution.repos + the repo_anchors re-stamp, before the commit like the host's
        data = _stamp_set_repo(data, plan)
    write_json(pdir / "phase.json", data)
    if plans:
        append_event("phase_parallel_started", phase=args.phase, branch=branch, worktree=str(nested_wt),
                     host_branch=host_branch, host_worktree=str(host_wt), repos={p["name"]: p["branch"] for p in plans})
    else:
        append_event("phase_parallel_started", phase=args.phase, branch=branch, worktree=str(nested_wt),
                     host_branch=host_branch, host_worktree=str(host_wt))
    rebuild_index_and_state()
    stamp_paths = [str(pdir.relative_to(ROOT)), *stamp_works_files()]
    subject = stamp_message or f"chore(works): opt {args.phase} into parallel execution"
    if cloud:  # one batch now, compare-and-swap on phase.json; a 409 puts the files back and refuses, nothing cut
        cloud_push_now(restore, f"{'phase reopen' if stamp_message else 'worktree start'} {args.phase}", [pfolder])
    else:
        _git(["add", "--", *stamp_paths])
        _git(["commit", "--only", "-m", subject, "--", *stamp_paths])

    q = shlex.quote
    host_add = (["worktree", "add", "-b", host_branch, str(host_wt), base_sha] if host_branch_created
                else ["worktree", "add", str(host_wt), host_branch])
    steps = [
        (["git", "-C", str(host), *host_add], host),
        (["git", "-C", str(ROOT), "worktree", "add", "-b", branch, str(nested_wt), "HEAD"], ROOT),
    ]
    steps += [(_set_repo_add_cmd(plan), plan["main"]) for plan in plans]  # P40.S6: repo worktrees, inside the host worktree
    local_md = host / "CLAUDE.local.md"
    copy_cmd = f"cp {q(str(local_md))} {q(str(host_wt / 'CLAUDE.local.md'))}"

    def remaining(i):
        cmds = [" ".join(q(part) for part in cmd) for cmd, _cwd in steps[i:]]
        if local_md.is_file():
            cmds.append(copy_cmd)
        return "\n".join(f"  {c}" for c in cmds)

    for i, (cmd, cwd) in enumerate(steps):
        proc = _git(cmd[3:], cwd=cwd, check=False)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
            undo = (f"\nor give up on the pair: git -C {q(str(host))} worktree remove {q(str(host_wt))}, then un-stamp {args.phase} by hand "
                    f"(delete the execution block from {shown(pdir)}/phase.json and commit)" if i == 1 else "")
            raise SystemExit(
                f"{' '.join(cmd[3:5])} failed: {detail}\n"
                f"the stamp for {args.phase} is already committed in the nested repo; fix the cause and finish by hand, in this order:\n"
                f"{remaining(i)}{undo}")
    copied = False
    if local_md.is_file():
        try:
            shutil.copyfile(local_md, host_wt / "CLAUDE.local.md")
            copied = True
        except OSError as exc:
            raise SystemExit(f"copying CLAUDE.local.md failed: {exc}\nboth worktrees exist; without the copy a session there loads no workspace contract. Finish by hand:\n  {copy_cmd}")
    joined = None
    if cloud:  # the phase checkout: its own [cloud] table and its own sync base, its truth set taken from sikstack
        print("waiting on sikstack: the phase checkout joins it (link --phase-join: it copies this checkout's files and "
              "downloads only what differs)", file=sys.stderr, flush=True)
        code, out = cloud_phase_checkout_join(nested_wt, host_wt, child)
        if code != 0:
            raise SystemExit(f"{out}\nthe worktrees are cut and {args.phase} is leased to {child} in sikstack, but its checkout did not join; "
                             f"fix the cause and finish by hand: cd {q(str(host_wt))} && {WORKFLOW_CMD} link --phase-join "
                             f"(or give the phase back: {WORKFLOW_CMD} worktree teardown {args.phase}, from this checkout)")
        joined = (out.splitlines() or [""])[-1]
    print(f"phase {args.phase} now runs in its own worktree pair (nested install)")
    print(f"branch={branch}")
    print(f"worktree={nested_wt}")
    print(f"host_worktree={host_wt}")
    print(f"host_branch={host_branch} ({'created by worktree start' if host_branch_created else 'reused: it existed and was not checked out'})")
    print(f"host_base={base_ref} ({base_sha})")
    print(f"host_anchors.created={anchor} ({'the base' if host_branch_created else 'merge-base of the base and the reused branch'}) -- phase scope's base")
    for plan in plans:
        print(_set_repo_line(plan))
    if nested_repos():  # P40.S6: multi-repo only
        outside = [r["name"] for r in nested_repos() if r["name"] not in {p["name"] for p in plans}]
        if outside:
            print(f"not in this set: {', '.join(outside)} -- inside the set phase scope skips them, never reading their main checkouts")
    if cloud:
        print(f"lease={child} -- the stamp went to sikstack as one batch (execution.lease.checkout={child}); no workflow commit: "
              f"a linked checkout's history is sikstack's revisions")
        print(joined)
        print(f"the nested worktree is the phase's own linked checkout; /{WORKTREES_DIR}/ is excluded via the host's .git/info/exclude")
    else:
        print(f"stamp committed in the nested repo: {subject} -- only {shown(pdir)}/ plus the regenerated works/ files; "
              f"everything else dirty or staged stayed behind, uncommitted")
        print(f"the nested worktree starts from that commit (HEAD); /{WORKTREES_DIR}/ is excluded via the host's .git/info/exclude")
    print("CLAUDE.local.md copied into the host worktree" if copied else f"note: no {local_md} to copy -- a session in the host worktree loads no workspace contract")
    print(f"next: enter the host worktree in this session (Claude Code: EnterWorktree with path={host_wt}) or open a session there, run "
          f"{WORKFLOW_CMD} next (it prints stream={branch}), and drive the phase from that checkout")
    if cloud:
        print(f"there: product commits go to {'each repo' + chr(39) + 's branch in its worktree (git -C <repo path>)' if plans else host_branch}; "
              f"workflow state syncs with sikstack at each command's boundary (never a workflow commit), and this checkout's commands "
              f"refuse {args.phase} while it is leased to {child}")
    elif plans:
        print(f"there: product commits go to each repo's branch in its worktree (git -C <repo path>); workflow commits go to git -C {rel.as_posix()} "
              f"(the nested worktree, on {branch}); {host_branch} carries only the host's own files")
    else:
        print(f"there: product commits go to {host_branch} in the host worktree; workflow commits go to git -C {rel.as_posix()} (the nested worktree, on {branch})")
    print(f"this stream's pointer now skips {args.phase}; the host branch is integrated by the host's own custom (repo convention), never merged by the engine")
    return host_wt, nested_wt
