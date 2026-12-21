"""`phase reopen` (P52: a done phase whose PR is still open), `worktree add-repo` and `worktree teardown`."""
from __future__ import annotations

import json
import os
import shlex
from pathlib import Path

from wf_store import HOST_ROOT, NESTED, ROOT, shown, WORKFLOW_CMD
from wf_model import ACTIVE, MAIN_HOST, nested_repo_path, nested_repos, now_iso, read_json, slugify, WORKTREES_DIR
from wf_stamp import stamp_works_files, write_json
from wf_ids import all_active_phases, append_event, archived_phase_ids, phase_execution, phase_pinned
from wf_gitio import (
    _branch_exists, _git, _git_available, _git_operation_in_progress, _require_git_repo, _rev_parse, _worktree_entries,
)
from wf_select import current_stream, git_current_branch, phase_acceptance
from wf_section import rebuild_index_and_state
from wf_phases import require_phase
from wf_review import _drive_review_slices
from wf_cold import linked as cold_linked, logged_events

from wf_repo_base import _in_worktree_set, _repo_default_branch
from wf_pr import phase_pr, _pr_diff_ref, _pr_label, _pr_one_repo
from wf_pr_sync import _pr_open_entries
from wf_teardown import _parallel_teardown_nested
from wf_worktree_nested import (
    _parallel_start_nested, _set_repo_add_cmd, _set_repo_line, _set_repo_plan, _stamp_set_repo,
)
from wf_git import _phase_branch


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cloud_checkout": (
        'cloud_lease_lost',
    ),
}


# --- reopen a done phase whose PR is still open (P52) -----------------------------------------------
# A change request after the phase is done and its PR is open, the team's (a team repo leaves the PR open at
# the close) or the operator's (a waived gate's close, a red CI, a request after Ready). The operator's word
# reopens the SAME phase: `in_progress` + `changes_requested`, a required gate
# re-opened, and its fix round runs on the existing PR branch -- never a second PR, never a force-push.
# Nested: its own worktree pair, the host worktree ON that branch, so a phase running at the time never
# waits. At root the PR branch carries the phase's record itself, so the reopen runs IN PLACE in the
# checkout that holds it (see `_reopen_root`). Local only: no push, merge, force-push or gh call.

REOPEN_REFUSED = "nothing was written"


def _same_path(a, b) -> bool:
    return isinstance(a, str) and os.path.realpath(a) == os.path.realpath(str(b))


def _branch_at(path: Path):
    """Current branch name checked out in `path`, or None (detached HEAD / error)."""
    proc = _git(["symbolic-ref", "--short", "-q", "HEAD"], cwd=path, check=False)
    return (proc.stdout.strip() or None) if proc.returncode == 0 else None


def _previous_host_branch(phase_id: str, old):
    """The host branch of an earlier run of `phase_id`: from `execution` if still present, else from the
    latest `phase_parallel_torndown` / `phase_parallel_started` / `phase_reopened` event (through
    `wf_cold.logged_events`, which reads local disk or sikstack's event log in linked checkouts)."""
    hb = (old or {}).get("host_branch") if isinstance(old, dict) else None
    if isinstance(hb, str) and hb.strip():
        return hb.strip()
    for ev in reversed(logged_events()):
        if ev.get("phase") != phase_id:
            continue
        if ev.get("type") in ("phase_parallel_torndown", "phase_parallel_started"):
            cand = ev.get("host_branch")
            if not (isinstance(cand, str) and cand.strip()) and isinstance(ev.get("execution"), dict):
                cand = ev["execution"].get("host_branch")
            if isinstance(cand, str) and cand.strip():
                return cand.strip()
        elif ev.get("type") == "phase_reopened" and isinstance(ev.get("previous_execution"), dict):
            cand = ev["previous_execution"].get("host_branch")
            if isinstance(cand, str) and cand.strip():
                return cand.strip()
    return None


def _reopen_refuse(phase_id: str, why: str) -> None:
    raise SystemExit(f"phase reopen {phase_id}: refused -- {why} -- {REOPEN_REFUSED}")


def _reopen_pick(phase_id: str, entries: list, branch_arg) -> list:
    """The open PR entry per repo the reopen works on: the only one; else `--branch`'s; else the unique
    top of a stack (an entry no other open entry of that repo is based on). A repo with two or more carved open PRs is
    never picked by that rule (each takes its own component's fixes): with no `--branch` it is refused, and when
    `--branch` names another repo's branch it is left out of the reopen and listed. Refuses an ambiguous repo."""
    by_repo = {}
    for e in entries:
        by_repo.setdefault(e.get("repo"), []).append(e)
    picked, left = [], []
    for repo, group in by_repo.items():
        carved = [e for e in group if isinstance(e.get("carved_from"), dict)]
        if branch_arg:
            hit = [e for e in group if e.get("branch") == branch_arg]
            if hit:
                picked.append(hit[0])
                continue
            if len(by_repo) == 1:
                _reopen_refuse(phase_id, f"--branch {branch_arg} names no open PR of {phase_id} "
                                         f"(open: {', '.join(_pr_label(e) for e in group)})")
        if len(group) == 1:
            picked.append(group[0])
            continue
        if branch_arg and carved:  # P144: --branch names one branch; a carved repo it does not name is not guessed
            left.append((repo, group))
            continue
        bases = {e.get("base") for e in group}
        tops = [e for e in group if e.get("branch") not in bases]
        if len(tops) == 1 and not carved:  # --branch named another repo's branch: this one's top
            picked.append(tops[0])
            continue
        if carved:  # P144: after its PRs open a carved branch is an ordinary PR branch, and it takes its own component's fixes
            _reopen_refuse(phase_id, f"{len(group)} open PRs in {repo or _pr_one_repo()}, carved by component ("
                                     f"{', '.join(_pr_label(e) + ': ' + e['carved_from']['component'] for e in carved)}); the fixes go on "
                                     f"the carved branch of the component they change: name it with --branch <b>")
        _reopen_refuse(phase_id, f"{len(group)} open PRs in {repo or _pr_one_repo()} ({', '.join(_pr_label(e) for e in group)}) and no single "
                                 f"top of a stack; name the one whose branch takes the fixes with --branch <b>")
    if not picked:
        _reopen_refuse(phase_id, f"--branch {branch_arg} names no open PR of {phase_id} "
                                 f"(open: {', '.join(_pr_label(e) for e in entries)})")
    for repo, group in left:
        print(f"reopen_left={repo}: {', '.join(_pr_label(e) for e in group)} -- carved, and --branch names none of them, so this "
              f"reopen leaves {repo} out; a fix there joins from inside the worktree set: {WORKFLOW_CMD} worktree add-repo "
              f"{phase_id} --repo {repo}=<its component's carved branch>")
    return picked


def _reopen_apply(pdir: Path, data: dict, note: str) -> dict:
    """The reopen's verdict, as `review --verdict changes_requested` records it: `status` ->
    in_progress, `review` = changes_requested with the note, the REVIEW slice(s) driven the same way, and
    a REQUIRED gate re-opened (walkthrough, requested_at, cleared_at -> null; `required` and the operator's
    note survive). A waived gate stays waived. `completed_at`, the `pr` block and the anchors are kept. Writes the slice files and their events; the caller writes phase.json."""
    old_status = data.get("status")
    data["review"] = {"status": "changes_requested", "reviewed_at": now_iso(), "reviewer": None, "note": note,
                      "fix_passes": 1}  # the reopen is the change request that opens this cycle's first fix round
    acceptance = phase_acceptance(data)
    gate = "none"
    if acceptance is not None:
        if acceptance.get("required") is True:
            acceptance.update({"walkthrough": None, "requested_at": None, "cleared_at": None})
            acceptance.pop("words", None)
            gate = "reopened"
        elif acceptance.get("required") is False:
            gate = "waived"
    data["status"] = "in_progress"
    driven = _drive_review_slices(pdir, "changes_requested")
    return {"old_status": old_status, "gate": gate, "slices": driven, "note": note}


def _reopen_read_hint(note: str) -> str:
    """What the fix round reads first, by whose request the reopen note says it is (P52 F4)."""
    who = note.strip().lower()
    team = "the team's review (gh pr view <n> --json reviews,comments)"
    operator = f"the operator's request (the reopen note {note.strip()!r}, plus any PR comment or failing check it points at)"
    if who.startswith("team-reported:"):
        return f"read {team}"
    if who.startswith("operator-reported:"):
        return f"read {operator}"
    return "read the change request: a team's review (gh pr view <n> --json reviews,comments), or an operator's request (the reopen note, plus any PR comment or failing check it points at)"


def _reopen_report(phase_id: str, label: str, where, outcome: dict) -> None:
    slices = ", ".join(f"{sid} {old} -> changes_requested" for sid, old in outcome["slices"]) or "no REVIEW slice"
    gate = {"reopened": "the required acceptance gate is re-opened (walkthrough, requested_at, cleared_at reset)",
            "waived": "the waived acceptance gate stays waived", "none": "no acceptance gate block"}[outcome["gate"]]
    print(f"reopened={phase_id} branch={label} worktree={where}")
    print(f"phase {phase_id}: {outcome['old_status']} -> in_progress, review changes_requested ({slices}); {gate}; "
          f"completed_at and the pr block kept")
    print(f"next: the fix round in that checkout, on {label} -- {_reopen_read_hint(outcome.get('note') or '')}, cut fix slices "
          f"({WORKFLOW_CMD} slice new --phase {phase_id} --slice {phase_id}.F<n> --kind fix), then the re-review; at its would-pass push the fixes "
          f"(git push, never --force) and replace the body (pr check, then gh pr edit <n> --body-file <body>), never a second PR; then the gate if "
          f"required and the close again: the pr skill's reference/reopen.md")


def cmd_reopen_phase(args: argparse.Namespace) -> None:
    """`phase reopen <P> --note "team-reported: <what>"|"operator-reported: <what>" [--slug <s>] [--worktree <path>] [--branch <b>]
    [--host-branch <name>]` (P52): reopen a DONE phase whose PR is still open, on the operator's word, for
    a change request after the pass, the team's or the operator's.

    Guards, all before any write, each naming itself: the phase is active (an archived one is refused as
    archived), `done`, has an open PR (`_pr_open_entries`: every PR merged is refused, naming pr sync),
    a non-empty note, runs from the default stream with no git operation in progress, and its PR branch is
    free (checked out in no worktree; the host's main checkout holding it is told how to switch off it).

    Nested (the main case): `_parallel_start_nested` on the recorded host branch (reused, anchored at the
    merge-base of the recorded base and the branch), the reopen's verdict applied inside its stamp commit
    (`on_stamp`). The nested side gets `phase/P<N>-<slug>`, or
    `-reopen<k>` when that name is taken (never a merged branch). An `execution` block left by an earlier,
    torn-down run is replaced (its facts go into the `phase_reopened` event); one still holding a worktree,
    or v42's pin, is refused. A multi-repo host builds the set from each repo's open PR branch.

    Root: `_reopen_root`, in place. Never pushes, merges, force-pushes or calls gh."""
    phase_id = args.phase
    note = (args.note or "").strip()
    pdir = ACTIVE / phase_id
    if not (pdir / "phase.json").exists():
        if phase_id in archived_phase_ids():
            _reopen_refuse(phase_id, f"{phase_id} is archived; a reopen works on an active phase only -- bring it back as it was with "
                                     f"{WORKFLOW_CMD} phase restore {phase_id}, then reopen it if it is done with a PR open; or make a new "
                                     f"change request (the team's or the operator's) a new phase (create-phase)")
        raise SystemExit(f"phase not found: {phase_id}")
    data = read_json(pdir / "phase.json")
    old = data.get("execution")
    execution = phase_execution(data)
    if data.get("status") != "done":
        if NESTED is not None and execution is not None:
            wt = execution.get("host_worktree") or execution.get("worktree")
            in_own_wt = (
                (execution.get("host_worktree") is not None or execution.get("worktree") is not None)
                and (HOST_ROOT is not None and _same_path(execution.get("host_worktree"), HOST_ROOT) if execution.get("host_worktree") else True)
                and (_same_path(execution.get("worktree"), ROOT) if execution.get("worktree") else True)
            )
            if wt and Path(wt).is_dir() and not in_own_wt:
                _reopen_refuse(
                    phase_id,
                    f"{phase_id}'s live worktree is still active (worktree={wt}) and this checkout's copy is "
                    f"{data.get('status')!r} (not merged yet); run phase reopen inside that live worktree "
                    f"(cd {shlex.quote(str(wt))} && {WORKFLOW_CMD} phase reopen {phase_id} --note \"...\"), "
                    f"or finish its integration and {WORKFLOW_CMD} worktree teardown {phase_id} first",
                )
        _reopen_refuse(phase_id, f"{phase_id} is {data.get('status')!r}, not 'done'; a phase still in flight takes the change request in its "
                                 f"own fix round ({WORKFLOW_CMD} review {phase_id} --verdict changes_requested)"
                       + ("" if NESTED is not None else f" -- at root a phase's record is only as current as this checkout's branch: if {phase_id} "
                                                        f"is done on its PR branch, run phase reopen where that branch is checked out"))
    entries = _pr_open_entries(data)
    if not entries:
        block = phase_pr(data)
        if block is not None and isinstance(block.get("waived"), dict):
            why = "its PR is waived, so there is no PR to reopen"
        elif block is not None and any(e.get("url") for e in block["branches"]):
            why = (f"every recorded PR reads state=merged ({', '.join(_pr_label(e) for e in block['branches'] if e.get('url'))}); "
                   f"merged state is only as fresh as the last sync -- refresh it with {WORKFLOW_CMD} pr sync {phase_id}, and a change "
                   f"request on merged work is a new phase")
        else:
            why = "it records no opened PR (no pr branch entry with a URL)"
        _reopen_refuse(phase_id, why)
    closed = [e for e in entries if e.get("state") == "closed"]
    open_entries = [e for e in entries if e.get("state") != "closed"]
    branch_arg = getattr(args, "branch", None)
    if not open_entries:
        labels_closed = ", ".join(_pr_label(e) for e in closed)
        cmd = f"gh pr reopen {closed[0]['url']}" if len(closed) == 1 else "gh pr reopen <url>"
        _reopen_refuse(phase_id, f"every unmerged PR reads state=closed without merging ({labels_closed}); "
                                 f"reopen it on GitHub first ({cmd}), then refresh with {WORKFLOW_CMD} pr sync {phase_id}")
    if branch_arg:
        closed_hit = next((e for e in closed if e.get("branch") == branch_arg), None)
        if closed_hit and not any(e.get("branch") == branch_arg for e in open_entries):
            _reopen_refuse(phase_id, f"--branch {branch_arg} ({_pr_label(closed_hit)}) reads state=closed without merging; "
                                     f"reopen it on GitHub first (gh pr reopen {closed_hit['url']}), then refresh with {WORKFLOW_CMD} pr sync {phase_id}")
    if not note:
        _reopen_refuse(phase_id, "--note is empty; say whose change request it is and what it asks: --note \"team-reported: <what>\" or --note \"operator-reported: <what>\"")
    _require_git_repo()
    phases = all_active_phases()
    stream = current_stream(phases)
    own_branch = (execution or {}).get("branch")
    in_own_nested_wt = (
        NESTED is not None
        and execution is not None
        and bool(stream)
        and stream == own_branch
        and _same_path(execution.get("worktree"), ROOT)
        and _same_path(execution.get("host_worktree"), HOST_ROOT)
    )
    if stream and not (NESTED is None and stream == own_branch) and not in_own_nested_wt:
        live_wt = (execution or {}).get("host_worktree") or (execution or {}).get("worktree")
        if NESTED is not None and live_wt and Path(live_wt).is_dir():
            _reopen_refuse(phase_id, f"this checkout is on parallel stream {stream}, not {phase_id}'s worktree; run phase reopen inside "
                                     f"{phase_id}'s live worktree (cd {shlex.quote(str(live_wt))} && {WORKFLOW_CMD} phase reopen {phase_id} --note \"...\"), "
                                     f"or from the default stream after worktree teardown {phase_id}")
        _reopen_refuse(phase_id, f"this checkout is on parallel stream {stream}; run phase reopen from the default stream")
    busy = _git_operation_in_progress()
    if busy:
        _reopen_refuse(phase_id, f"a {busy} is in progress in this checkout; finish or abort it first")
    picked = _reopen_pick(phase_id, open_entries, branch_arg)
    if NESTED is None:
        _reopen_root(args, pdir, data, picked, note, stream)
        return
    if in_own_nested_wt:
        _reopen_nested_in_place(args, pdir, data, execution, picked, note, stream)
        return
    if getattr(args, "host_branch", None) and not nested_repos():
        _reopen_refuse(phase_id, "--host-branch is for a multi-repo host only; a single-repo host's worktree goes on the PR branch itself")
    if phase_pinned(data):
        _reopen_refuse(phase_id, f"{phase_id} carries v42's legacy pin to the default stream (execution.mode=default); un-pin it by hand: "
                                 f"delete the execution block from {shown(pdir)}/phase.json first")
    if old is not None and execution is None:
        _reopen_refuse(phase_id, f"{phase_id} carries an execution block that is not a parallel stamp: {json.dumps(old, ensure_ascii=False)}")
    if old is not None and (old.get("worktree") is not None or old.get("host_worktree") is not None):
        wt = old.get("host_worktree") or old.get("worktree")
        if wt and Path(wt).is_dir():
            _reopen_refuse(phase_id, f"{phase_id}'s worktree pair is still active (worktree={wt}); reopen it in place inside that checkout "
                                     f"(cd {shlex.quote(str(wt))} && {WORKFLOW_CMD} phase reopen {phase_id} --note \"...\"), or finish its "
                                     f"integration and {WORKFLOW_CMD} worktree teardown {phase_id} first, then re-run")
        _reopen_refuse(phase_id, f"{phase_id}'s earlier worktree pair is still stamped (worktree={wt}); "
                                 f"finish its integration and {WORKFLOW_CMD} worktree teardown {phase_id} first, then re-run")
    host = HOST_ROOT
    if host is None or not _git_available(cwd=host):
        _reopen_refuse(phase_id, f"the nested install's host {host} is not a git work tree")
    repos = nested_repos()
    set_repos, host_branch, host_base = [], None, None
    if repos:
        registry = {r["name"]: r for r in repos}
        for e in picked:
            repo = registry.get(e.get("repo"))
            if repo is None:
                _reopen_refuse(phase_id, f"{_pr_label(e)} names no registered repo")
            main = nested_repo_path(repo)
            base = _pr_diff_ref(main, e.get("base"))[1]
            if not base:
                _reopen_refuse(phase_id, f"{_pr_label(e)}: its recorded base {e.get('base')} is neither origin/{e.get('base')} nor a local branch in "
                                         f"{main} (the engine never fetches)")
            set_repos.append((repo, e["branch"], base))
        host_branch = (getattr(args, "host_branch", None) or "").strip() or _previous_host_branch(phase_id, old)
        if host_branch is None:
            _reopen_refuse(phase_id, "a multi-repo host's worktree needs a host branch (it carries no product), and no earlier run of this phase "
                                     "recorded one; name it by the host's custom: --host-branch <name>")
    else:
        entry = picked[0]
        host_branch = entry["branch"]
        host_base = _pr_diff_ref(host, entry.get("base"))[1]
        if not host_base:
            _reopen_refuse(phase_id, f"{_pr_label(entry)}: its recorded base {entry.get('base')} is neither origin/{entry.get('base')} nor a local "
                                     f"branch in the host {host} (the engine never fetches: fetch first)")
    checks = [(host, b) for b in ([host_branch] if not repos else [])] + [(nested_repo_path(r), b) for r, b, _base in set_repos]
    for path, b in checks:
        if not _rev_parse(f"refs/heads/{b}", cwd=path):
            remote = _rev_parse(f"refs/remotes/origin/{b}", cwd=path)
            _reopen_refuse(phase_id, f"the PR branch {b} is not a local branch in {path}" + (
                f"; it exists as origin/{b} -- create it there first: git -C {path} branch {b} origin/{b}" if remote else
                " (the engine never fetches and never invents the branch: fetch it first)"))
        holder = next((p for p, ref in _worktree_entries(cwd=path) if ref == f"refs/heads/{b}"), None)
        if holder:
            if os.path.realpath(holder) == os.path.realpath(str(path)):
                default = _repo_default_branch(path) or "<default>"
                _reopen_refuse(phase_id, f"the PR branch {b} is checked out in the main checkout {path}; a branch lives in one worktree at a time, "
                                         f"so switch that checkout off it first (the engine never switches it for you): git -C {path} switch {default}")
            _reopen_refuse(phase_id, f"the PR branch {b} is checked out in {holder}; a branch lives in one worktree at a time -- run the fix round "
                                     f"there, or switch that checkout off it first")
    branch = _phase_branch(phase_id, data.get("name") or phase_id, args.slug)
    taken = lambda b: _branch_exists(b) or any((phase_execution(p) or {}).get("branch") == b for p in phases if p.get("id") != phase_id)  # noqa: E731
    if taken(branch):
        if args.slug:
            _reopen_refuse(phase_id, f"branch {branch} already exists or is stamped on another phase (pass another --slug)")
        branch = next((f"{branch}-reopen{k}" for k in range(2, 100) if not taken(f"{branch}-reopen{k}")), None)
        if branch is None:
            _reopen_refuse(phase_id, "no free phase branch name; pass --slug <s>")
    labels = ",".join(_pr_label(e) for e in picked)
    outcome = {}

    def on_stamp(stamped: dict, host_wt: Path, nested_wt: Path) -> None:
        outcome.update(_reopen_apply(pdir, stamped, note))
        append_event("phase_reopened", phase=phase_id, note=note, branch=labels, worktree=str(host_wt), nested_branch=branch,
                     previous_execution=old)

    host_wt, _nested_wt = _parallel_start_nested(args, pdir, data, branch, host_branch, host_base, set_repos, on_stamp=on_stamp,
                                                 stamp_message=f"chore(works): reopen {phase_id} in its own worktree")
    if old is not None:
        print(f"replaced the earlier run's execution block (branch={old.get('branch')}, worktree=null); its facts are in the phase_reopened event")
    _reopen_report(phase_id, labels, host_wt, outcome)


def _reopen_nested_in_place(args: argparse.Namespace, pdir: Path, data: dict, execution: dict, picked: list, note: str, stream: str) -> None:
    """In-place reopen inside a done-but-unlanded worktree phase's own live checkout (both local and linked/cloud):
    keeps the existing `execution` block and lease intact, cuts no second worktree, verifies every picked PR branch
    is checked out in this worktree set with no git op in progress, and applies `_reopen_apply`."""
    phase_id = args.phase
    if args.worktree or args.slug or getattr(args, "host_branch", None):
        _reopen_refuse(phase_id, "--worktree, --slug and --host-branch cut a new worktree; this checkout is already "
                                 f"{phase_id}'s active worktree, where phase reopen runs in place (drop those flags)")
    host = HOST_ROOT
    if host is None or not _git_available(cwd=host):
        _reopen_refuse(phase_id, f"the nested install's host worktree {host} is not a git work tree")
    host_busy = _git_operation_in_progress(cwd=host)
    if host_busy:
        _reopen_refuse(phase_id, f"a {host_busy} is in progress in the host worktree {host}; finish or abort it first")
    repos = nested_repos()
    if repos:
        registry = {r["name"]: r for r in repos}
        stamped = execution.get("repos") if isinstance(execution.get("repos"), dict) else {}
        for e in picked:
            rname, pr_branch = e.get("repo"), e["branch"]
            if rname not in registry:
                _reopen_refuse(phase_id, f"{_pr_label(e)} names no registered repo")
            if rname not in stamped:
                _reopen_refuse(phase_id, f"repo {rname} (PR branch {pr_branch}) is not active in this worktree set; add it here first "
                                         f"({WORKFLOW_CMD} worktree add-repo {phase_id} --repo {rname}={pr_branch}), then re-run")
            r_stamp = stamped.get(rname) if isinstance(stamped.get(rname), dict) else None
            rwt_str = (r_stamp or {}).get("worktree")
            if not rwt_str or not Path(rwt_str).is_dir():
                if rwt_str:
                    q = shlex.quote
                    main = nested_repo_path(registry[rname])
                    _reopen_refuse(
                        phase_id,
                        f"repo {rname} (PR branch {pr_branch}) is already stamped in this worktree set, but its worktree "
                        f"{rwt_str} is missing on disk; recreate it first "
                        f"(git -C {q(str(main))} worktree prune && git -C {q(str(main))} worktree add {q(str(rwt_str))} {q(pr_branch)}), "
                        f"or finish integration and run {WORKFLOW_CMD} worktree teardown {phase_id} then reopen from the default stream",
                    )
                _reopen_refuse(
                    phase_id,
                    f"repo {rname} (PR branch {pr_branch}) is already stamped in this worktree set with no active worktree on disk "
                    f"(worktree=null); finish integration and run {WORKFLOW_CMD} worktree teardown {phase_id}, then reopen from the default stream",
                )
            rwt = Path(rwt_str)
            if not _git_available(cwd=rwt):
                _reopen_refuse(phase_id, f"repo {rname}'s worktree {rwt} is not a git work tree")
            rbusy = _git_operation_in_progress(cwd=rwt)
            if rbusy:
                _reopen_refuse(phase_id, f"a {rbusy} is in progress in repo {rname}'s worktree {rwt}; finish or abort it first")
            cur = _branch_at(rwt)
            if cur != pr_branch:
                _reopen_refuse(phase_id, f"repo {rname}'s worktree ({rwt}) is on {cur or 'a detached HEAD'}, not the open PR branch "
                                         f"{pr_branch}; switch it first (git -C {shlex.quote(str(rwt))} switch {pr_branch}), then re-run")
    else:
        pr_branch = picked[0]["branch"]
        cur = _branch_at(host)
        if cur != pr_branch:
            _reopen_refuse(phase_id, f"this worktree ({host}) is on {cur or 'a detached HEAD'}, not the open PR branch {pr_branch}; "
                                     f"switch it first (git -C {shlex.quote(str(host))} switch {pr_branch}), then re-run")
    labels = ",".join(_pr_label(e) for e in picked)
    outcome = _reopen_apply(pdir, data, note)
    write_json(pdir / "phase.json", data)
    append_event("phase_reopened", phase=phase_id, note=note, branch=labels, worktree=str(host), nested_branch=stream,
                 in_place=True, previous_execution=execution)
    rebuild_index_and_state()
    lease = (execution.get("lease") or {}).get("checkout") if isinstance(execution.get("lease"), dict) else None
    kept = f" (execution and lease {lease} kept)" if lease else " (execution kept)"
    print(f"reopen: in place -- {phase_id}'s active worktree on {stream} already holds {labels}{kept}; no second worktree was cut")
    _reopen_report(phase_id, labels, host, outcome)


def _reopen_root(args: argparse.Namespace, pdir: Path, data: dict, picked: list, note: str, stream) -> None:
    """The root shape of `phase reopen` (P52, decided in S3): IN PLACE, in the checkout that holds the PR
    branch. At root the PR branch carries the product AND the phase's record (pr branch switched the
    checkout to it, and the slice commits landed there), so a done record with an open PR exists only
    where that branch -- or one stacked on it -- is checked out. A worktree on the PR branch would need the
    reopen's stamp on a second branch, forking the phase's record into a conflict at the next stack merge,
    and a local integration the open PR forbids. So: no worktree, no stamp, no commit (like review);
    the transition is written here and the fix round commits on the PR branch. A phase running in this
    checkout on another branch keeps running: cut a worktree on the PR branch by hand and reopen there."""
    phase_id = args.phase
    if args.worktree or args.slug or getattr(args, "host_branch", None):
        _reopen_refuse(phase_id, "--worktree, --slug and --host-branch are for a nested install; at root the reopen runs in place, in the "
                                 "checkout that holds the PR branch (no worktree is cut)")
    entry = picked[0]
    branch = entry["branch"]
    current = git_current_branch()
    if current != branch:
        holder = next((p for p, ref in _worktree_entries() if ref == f"refs/heads/{branch}"), None)
        if holder:
            _reopen_refuse(phase_id, f"at root the reopen runs in place on the PR branch, and {branch} is checked out in {holder}: run it there "
                                     f"(cd {holder} && {WORKFLOW_CMD} phase reopen {phase_id} --note \"...\")")
        q = shlex.quote
        # a sibling of the repo, never inside it: a worktree under the repo shows as untracked there unless excluded
        wt = ROOT.parent / f"{ROOT.name}-{slugify(branch.replace('/', '-'), fallback=phase_id.lower())}"
        _reopen_refuse(phase_id, f"at root the PR branch carries {phase_id}'s record, so the reopen runs in place where {branch} is checked out, "
                                 f"and this checkout is on {current or 'a detached HEAD'}. Either switch here at a slice boundary "
                                 f"(git switch {branch}), or, so a phase running here never waits, check it out beside this one and reopen there: "
                                 f"git worktree add {q(str(wt))} {branch} && cd {q(str(wt))} && {WORKFLOW_CMD} phase reopen {phase_id} --note \"...\"")
    outcome = _reopen_apply(pdir, data, note)
    write_json(pdir / "phase.json", data)
    append_event("phase_reopened", phase=phase_id, note=note, branch=_pr_label(entry), worktree=str(ROOT), nested_branch=None,
                 previous_execution=data.get("execution"))
    rebuild_index_and_state()
    print(f"reopen: in place -- at root {branch} carries {phase_id}'s record and this checkout is on it"
          + (f" (the phase's own stream {stream})" if stream else "")
          + "; no worktree was cut and nothing was committed (commit the phase folder and works/ with the round's first commit)")
    _reopen_report(phase_id, _pr_label(entry), ROOT, outcome)


def parallel_add_repo(args: argparse.Namespace) -> None:
    """`worktree add-repo <P> --repo <name>=<branch> [--repo-base <ref>] [--adopt]` (P40.S7, S2 §15,
    §18, §25): add one registered repo to a phase's worktree set MID-PHASE, run from INSIDE that set.

    Not a re-run of `worktree start`: mid-phase the phase's `phase.json` advances on its phase branch,
    so the stamp is written and committed HERE, in the set's nested worktree, never on the default
    stream (a default-stream stamp would diverge from the branch copy and conflict at merge). Create
    mode cuts `<host-wt>/<path>` (S6's guards, `_set_repo_plan`); `--adopt` (OQ3) stamps a worktree of
    the repo already sitting there, on `<branch>` -- a downstream phase's hand-made ones -- so teardown knows
    it; it keeps the operator's branch (`branch_created: false`) and cuts nothing. Order: every guard
    (nothing written on a refusal) -> the stamp (`_stamp_set_repo`: `execution.repos.<n>` plus the
    `repo_anchors` re-stamp) -> the nested commit `chore(works): add <repo> to <P>'s worktree set`
    (`--only` phase.json plus the regenerated works/ files: mid-phase the phase folder may hold the
    running slice's uncommitted files, which stay behind) -> create mode's `worktree add`; a failure
    after the commit prints the remaining command. Refused at root, on a single-repo nested install,
    outside a set, for another phase, for a name the SET's registry lacks, for a repo already stamped."""
    q = shlex.quote
    if NESTED is None:
        raise SystemExit("worktree add-repo is for a multi-repo host only (a nested install whose registry lists repos), run inside a phase's worktree set; "
                         "at root the phase branch is the only branch -- nothing was written")
    repos = nested_repos()
    if not repos:
        raise SystemExit("worktree add-repo is for a multi-repo host only; this nested install registers no repos (the host is the one repo, "
                         f"and the pair is all there is; register repos with {WORKFLOW_CMD} repo add <path>) -- nothing was written")
    if not _in_worktree_set():
        raise SystemExit(f"worktree add-repo runs inside the phase's worktree set (its host worktree, under {HOST_ROOT}/{WORKTREES_DIR}/), never on the "
                         f"default stream: mid-phase the phase's phase.json advances on its phase branch, so a stamp written here would diverge from the "
                         f"branch copy and conflict at merge. Open a session in the set and run it there; a phase with no set yet takes its repos at the "
                         f"start: {WORKFLOW_CMD} worktree start {args.phase} --host-branch <name> --repo <name>=<branch> -- nothing was written")
    _require_git_repo()
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    execution = phase_execution(data)
    phases = all_active_phases()
    stream = current_stream(phases)

    if not (execution and stream and execution.get("branch") == stream and _same_path(execution.get("worktree"), ROOT)
            and _same_path(execution.get("host_worktree"), HOST_ROOT)):
        mine = next((p.get("id") for p in phases if stream and (phase_execution(p) or {}).get("branch") == stream), None)
        where = f"this set runs {mine}, on {stream}" if mine else "this checkout is on no phase's stream"
        raise SystemExit(f"phase {args.phase} is not this worktree set's phase ({where}); run worktree add-repo inside {args.phase}'s own set "
                         f"-- nothing was written")
    name, sep, branch = (args.repo or "").partition("=")
    name, branch = name.strip(), branch.strip()
    refused = f"worktree add-repo {args.phase} refused -- nothing was written"
    if not sep or not name or not branch:
        raise SystemExit(f"{refused}: --repo {args.repo!r} needs the form <name>=<branch>; the branch is required -- name it by that repo's "
                         f"convention ({WORKFLOW_CMD} repo convention --repo <name>) and let the operator confirm it")
    registry = {r["name"]: r for r in repos}
    rel = Path(os.path.relpath(ROOT, HOST_ROOT)).as_posix()
    base_branch = execution.get("base_branch") or "<the default branch>"
    if name not in registry:
        raise SystemExit(f"{refused}: no repo named {name} is registered in this set's registry (the marker this nested worktree tracks on {stream}; "
                         f"registered: {', '.join(registry)}). Register it on the default stream ({WORKFLOW_CMD} repo add <path>, in the "
                         f"main host checkout {MAIN_HOST}), commit it there, then merge that into this phase branch: git -C {rel} merge --no-ff {base_branch}")
    stamped = execution.get("repos") if isinstance(execution.get("repos"), dict) else {}
    if name in stamped:
        prev = stamped[name] if isinstance(stamped[name], dict) else {}
        if prev.get("worktree"):
            raise SystemExit(f"{refused}: repo {name} is already in {args.phase}'s worktree set (worktree={prev.get('worktree')}, "
                             f"branch={prev.get('branch')}); one stamp per repo")
        raise SystemExit(f"{refused}: repo {name} is already stamped in {args.phase}'s worktree set and its worktree was torn down "
                         f"(branch={prev.get('branch')}, worktree=null); one stamp per repo, including a torn-down one, so the stamp stays as history")
    busy = _git_operation_in_progress()
    if busy:
        raise SystemExit(f"{refused}: a {busy} is in progress in the nested worktree {ROOT}; finish or abort it first -- the stamp commit must be an "
                         f"ordinary commit on {stream}")
    plan, problems = _set_repo_plan(registry[name], branch, args.repo_base, HOST_ROOT, HOST_ROOT, adopt=args.adopt, single_base=True)
    if problems:
        raise SystemExit(f"{refused}:\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(problems, 1)))

    # Every guard is above this line.
    data = _stamp_set_repo(data, plan)
    write_json(pdir / "phase.json", data)
    append_event("phase_parallel_repo_added", phase=args.phase, repo=name, branch=branch, worktree=str(plan["target"]), adopted=bool(args.adopt))
    rebuild_index_and_state()
    message = f"chore(works): add {name} to {args.phase}'s worktree set"
    stamp_paths = [str((pdir / "phase.json").relative_to(ROOT)), *stamp_works_files()]
    cloud = cold_linked()  # 0.14.0: the stamp reaches sikstack at this command's commit step, never a workflow commit
    if not cloud:
        _git(["add", "--", *stamp_paths])
        _git(["commit", "--only", "-m", message, "--", *stamp_paths])
    commit = "the stamp" if cloud else (_rev_parse("HEAD") or "HEAD")[:7]
    if not args.adopt:
        cmd = _set_repo_add_cmd(plan)
        proc = _git(cmd[3:], cwd=plan["main"], check=False)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
            raise SystemExit(
                f"git worktree add failed: {detail}\n"
                f"the stamp for {name} is already committed in the nested worktree ({commit} {message}); fix the cause and finish by hand:\n"
                f"  {' '.join(q(part) for part in cmd)}\n"
                f"or drop {name} from the set: git -C {q(rel)} revert --no-edit {commit}")
    print(f"repo {name} {'adopted into' if args.adopt else 'added to'} {args.phase}'s worktree set")
    print(_set_repo_line(plan, by="worktree add-repo"))
    if args.adopt:
        log = _git(["log", "--oneline", f"{plan['base_sha']}..refs/heads/{branch}"], cwd=plan["main"], check=False).stdout.splitlines()
        print(f"commits on {branch} beyond the base {plan['base']}: {len(log)} -- they come into {args.phase}'s scope (phase scope reads {name} "
              f"from {plan['anchor'][:7]})")
        for line in log[:5]:
            print(f"  {line}")
        if len(log) > 5:
            print(f"  ... {len(log) - 5} more: git -C {q(str(plan['target']))} log --oneline {plan['base_sha'][:7]}..{branch}")
    if cloud:
        print(f"stamp written to {shown(pdir)}/phase.json; it reaches sikstack with this command's batch (no workflow commit in a linked checkout)")
    else:
        print(f"stamp committed in the nested worktree, on {stream}: {commit} {message} -- only {shown(pdir)}/phase.json plus the regenerated "
              f"works/ files; everything else dirty or staged stayed behind, uncommitted")
    print(f"there: product commits for {name} go to {branch} in its worktree (git -C {plan['path']}); phase scope now reads {name} from it")


def parallel_teardown(args: argparse.Namespace) -> None:
    """Retire a merged parallel phase's worktree and branch, from the default stream.

    Refuses while the branch is unmerged (merging is a separate step). Clears the whole `execution`
    block (P71's L4), so `worktree status` stops listing the phase; the `phase_parallel_torndown`
    event keeps the block as history.

    In a nested personal install (P35) the phase has a worktree PAIR -- see `_parallel_teardown_nested`;
    `--discard-ignored` belongs to it and is refused at root.
    """
    discard_ignored = getattr(args, "discard_ignored", False)
    if NESTED is None and discard_ignored:
        raise SystemExit("--discard-ignored is for a nested personal install's paired teardown only; "
                         "at root, teardown removes the worktree as it always has -- nothing was removed")
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    if getattr(args, "lost", False):  # 0.23.0: a lease another checkout holds, released from here; no git step
        if discard_ignored:
            raise SystemExit("--discard-ignored and --lost do not go together: --lost removes nothing -- nothing was written")
        cloud_lease_lost(args.phase, pdir, data)
        return
    execution = phase_execution(data)
    if not execution:
        raise SystemExit(f"phase {args.phase} is not running in its own worktree (no parallel execution block)")
    branch = execution.get("branch")
    if not branch:
        raise SystemExit(f"phase {args.phase} has a parallel execution block with no branch; fix phase.json first")
    _require_git_repo()
    if git_current_branch() == branch:
        raise SystemExit(f"this checkout is on {branch}; run worktree teardown from the default stream (a worktree cannot remove itself)")
    branch_exists = _branch_exists(branch)
    cloud = cold_linked()  # 0.14.0: the phase branch holds no truth in a linked checkout, so nothing is merged
    if not cloud and branch_exists and _git(["merge-base", "--is-ancestor", branch, "HEAD"], check=False).returncode != 0:
        raise SystemExit(f"branch {branch} is not merged into HEAD; merge it first, then run: {WORKFLOW_CMD} worktree teardown {args.phase}")
    if NESTED is not None:
        _parallel_teardown_nested(args, pdir, data, execution, branch, branch_exists, discard_ignored, cloud=cloud)
        return
    removed = []
    worktree = execution.get("worktree")
    if worktree and Path(worktree).exists():
        proc = _git(["worktree", "remove", str(worktree)], check=False)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
            raise SystemExit(f"git worktree remove {worktree} failed: {detail}\nclean up that checkout (uncommitted work?) or drop it with `git worktree remove --force {worktree}`, then re-run")
        removed.append(f"worktree {worktree}")
    else:
        _git(["worktree", "prune"], check=False)
    if branch_exists:
        _git(["branch", "-d", branch])  # -d refuses an unmerged branch: a free second check
        removed.append(f"branch {branch}")
    old = data.pop("execution")
    write_json(pdir / "phase.json", data)
    append_event("phase_parallel_torndown", phase=args.phase, branch=branch, execution=old)
    rebuild_index_and_state()
    print(f"phase {args.phase} parallel checkout retired")
    for item in removed:
        print(f"removed {item}")
    if not removed:
        print("nothing to remove (worktree and branch were already gone)")
    print(f"execution=cleared (the phase_parallel_torndown event keeps it: branch={branch})")
    print("phase.json changed -- commit it with the rest of the merge cleanup")
