"""Phase status, the review (`review_phase`), the acceptance gate and `cmd_gate`."""
from __future__ import annotations

import argparse
import contextlib
import io
import json

from wf_store import HOST_ROOT, NESTED, ROOT, WORKFLOW_CMD
from wf_model import _one_line, nested_repos, now_iso, PHASE_STATUSES, read_json, REVIEW_VERDICTS, slice_closed
from wf_stamp import write_json
from wf_ids import append_event, head_commit, phase_execution, slice_dirs
from wf_gitio import _git, _rev_parse
from wf_select import design_stop, git_current_branch, new_acceptance, phase_acceptance
from wf_section import rebuild_index_and_state
from wf_phases import require_phase, _set_phase_status, _set_slice_status, _with_host_anchors


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_repo_base": (
        '_freeze_host_review_base', '_freeze_repo_anchors', 'NOT_IN_SET', '_phase_repo_path', '_repo_current_branch',
    ),
    "wf_scope": (
        'phase_scope', '_unquote',
    ),
    "wf_pr_record": (
        '_pr_draft_advice', 'require_pass_record', '_phase_scope_product_files',
    ),
    "wf_pr": (
        '_pr_label', 'phase_pr',
    ),
    "wf_pr_sync": (
        '_pr_open_entries',
    ),
    "wf_cloud": (
        'cloud_linked',
    ),
    "wf_cloud_boundary": (
        'COMMITTED_AT',
    ),
}


def set_phase_status(args: argparse.Namespace) -> None:
    if args.status not in PHASE_STATUSES:
        raise SystemExit(f"invalid phase status: {args.status}")
    pdir = require_phase(args.phase)
    old = _set_phase_status(pdir, args.status)
    append_event("phase_status_changed", phase=args.phase, old_status=old, new_status=args.status)
    rebuild_index_and_state()
    print(f"phase {args.phase}: {old} -> {args.status}")


def no_product_file(phase_id: str, data: dict) -> tuple:
    """`(True, read)` when no product file, committed or not, is found on the branch checked out in each repo phase
    `phase_id` works in: `read` names each with that branch, then each registered repo not read. A commit on another
    branch or in a repo outside the set is not seen, and `read` is all the caller may claim. Else `(False, why)`:
    files (the first three named), a recorded PR branch, or a read that did not succeed. `phase scope` gives each repo's
    base and pathspec; it reads a git failure as an empty list, so the two git reads run again here with their exit codes."""
    block = phase_pr(data)
    if "pr" in data and (block is None or block["branches"]):
        return False, f"it records the PR branch {_pr_label(block['branches'][0])}" if block else "its pr block is malformed"
    execution = phase_execution(data)
    if execution and git_current_branch() != execution.get("branch"):
        return False, f"it runs on {execution.get('branch')}, not in this checkout"
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            phase_scope(argparse.Namespace(phase=phase_id, base=None, head=None, json=True, repo=None, pathspec=False))
        scope = json.loads(buf.getvalue())
    except (SystemExit, Exception) as exc:  # noqa: BLE001 - a scope that cannot be read is an answer here: not known empty
        return False, f"phase scope could not be read: {_one_line(str(exc))}"
    host = data.get("host_anchors") if isinstance(data.get("host_anchors"), dict) else {}
    reads = [("this repo", ROOT, None, scope) if NESTED is None else ("the host", HOST_ROOT, host.get("created"), scope)]
    anchors = data.get("repo_anchors") if isinstance(data.get("repo_anchors"), dict) else {}
    skipped = []
    for repo in nested_repos():
        name = repo["name"]
        path, why = _phase_repo_path(repo, data)
        if path is None and why.startswith(NOT_IN_SET):
            skipped.append(name)
            continue  # another stream's: this phase's worktree set does not hold it
        if path is None:
            return False, f"phase scope could not read {name}: {why}"
        anchor = anchors.get(name) if isinstance(anchors.get(name), dict) else {}
        if anchor.get("branch") and _repo_current_branch(path) != anchor["branch"]:
            return False, f"{name} is not on {anchor['branch']}, the branch the phase recorded"
        reads.append((name, path, anchor.get("created"), next((r for r in scope.get("repos") or [] if r["name"] == name), {})))
    for name, cwd, created, part in reads:
        if not part.get("base") or (created and not _rev_parse(created, cwd=cwd)):
            return False, f"phase scope finds no base for {name}"
        for cmd in (["diff", "--name-only", part["base"], "HEAD"], ["status", "--porcelain", "--untracked-files=all"]):
            got = _git([*cmd, "--", *part["pathspec"]], cwd=cwd, check=False)
            if got.returncode != 0:
                return False, f"git could not read {name}: {_one_line(got.stderr)}"
            files = got.stdout.splitlines()
            if files:
                kind, start = ("changed", 0) if cmd[0] == "diff" else ("uncommitted", 3)  # past status's two letters
                more = f" and {len(files) - 3} more" if len(files) > 3 else ""
                named = _one_line(", ".join(_unquote(f[start:]) for f in files[:3]))
                return False, f"{len(files)} {kind} product file(s) in {name}: {named}{more}"
    read = ", ".join(f"{name} on {_repo_current_branch(cwd) or 'a detached HEAD'}" for name, cwd, _, _ in reads)
    return True, read + (f"; not read: {', '.join(skipped)} ({NOT_IN_SET})" if skipped else "")


def _require_slices_closed(phase_id: str, pdir: Path, data: dict, cmd: str) -> None:
    """Refuse `cmd`, a passing review or the close that records one, while a slice other than `<P>.REVIEW`, which the verdict
    itself closes, is neither done nor dropped: `check` calls that record invalid. In another checkout than the phase's own
    the copy read here may be old, so the refusal names that checkout and never the drop. Called before `cmd` writes anything."""
    slices = [read_json(sdir / "slice.json") for sdir in slice_dirs(pdir)]
    left = [f"{s.get('id')} ({s.get('status')})" for s in slices if s.get("id") != f"{phase_id}.REVIEW" and not slice_closed(s)]
    execution = phase_execution(data)
    if left and execution and git_current_branch() != execution.get("branch"):
        raise SystemExit(
            f"{cmd}: refused -- it runs on {execution.get('branch')}, not in this checkout, whose copy shows "
            f"{', '.join(left)}; run it in the phase's own checkout ({execution.get('host_worktree') or execution.get('worktree')}) -- "
            f"nothing was written")
    if left:
        raise SystemExit(
            f"{cmd}: refused -- not every slice is finished: {', '.join(left)}; finish each, or end one that "
            f"will not be made: {WORKFLOW_CMD} slice status <id> dropped --note \"<why>\" -- nothing was written")


def _require_acceptance_cleared(phase_id: str, data: dict) -> None:
    """Refuse a passing review while the operator acceptance gate is uncleared, or undeclared unless no product
    file is found where the phase works (`no_product_file`).

    Called before `review_phase` writes anything. Only `pass` is ever refused: an operator's
    failure report must stay recordable as `changes_requested` (or `blocked`).
    """
    acceptance = phase_acceptance(data)
    if acceptance is None:
        if "acceptance" in data:
            print(f"acceptance: phase {phase_id} has a malformed gate block -- treated as legacy (run: {WORKFLOW_CMD} check --no-rebuild)")
        else:
            print("acceptance: legacy phase (no gate block) -- pass recorded without an operator acceptance gate")
        return
    required = acceptance.get("required")
    if required is None:
        free, why = no_product_file(phase_id, data)
        if free:
            print(f"acceptance: no product file found in {why} -- pass recorded with no gate")
            return
        raise SystemExit(
            f"phase {phase_id} has not declared whether the operator must accept it; a pass cannot be recorded yet ({why}):\n"
            f"  {WORKFLOW_CMD} gate {phase_id} require                     (operator-visible: the operator walks what it made)\n"
            f"  {WORKFLOW_CMD} gate {phase_id} waive --note \"why\"          (nothing the operator can see)")
    if required is True and not acceptance.get("cleared_at"):
        raise SystemExit(
            f"phase {phase_id} requires operator acceptance and the gate is not cleared; show the operator what it made first:\n"
            f"  {WORKFLOW_CMD} gate {phase_id} open --walkthrough \"...\"    (orchestrator, after the review executor's validation and judgment)\n"
            f"  {WORKFLOW_CMD} gate {phase_id} clear --words \"<the operator's words>\"   (after the operator walks it)")


def _left_to_close_holds(phase_id: str, data: dict) -> list:
    """What the close still has left to do for `phase_id`, typed as `[(kind, text)]` — one definition shared by
    `review --verdict pass`, `phase rotate` and `phase archive --all`:
    - `"pr"` for every unmerged branch in an unwaived `pr` block (opened on GitHub or recorded with no URL yet),
      or when an unwaived `pr` block has no branch recorded yet and the phase scope holds product files;
    - `"set"` when the phase holds its own worktree set (`phase_execution(data)`).
    A legacy phase with no `pr` block, or a waived one, has no PR hold."""
    holds = []
    block = phase_pr(data)
    if block is not None and not isinstance(block.get("waived"), dict):
        if block["branches"]:
            for entry in block["branches"]:
                if entry.get("state") == "merged":
                    continue
                if entry.get("url"):
                    holds.append(("pr", f"PR {_pr_label(entry)} is {entry.get('state') or 'unsynced'}, not merged (pr sync {phase_id} reads it)"))
                else:
                    holds.append(("pr", f"PR branch {_pr_label(entry)} is not opened yet (close {phase_id} opens it, or pr record {phase_id} --waive)"))
        elif _phase_scope_product_files(phase_id):
            holds.append(("pr", f"product files in scope have no PR recorded yet (close {phase_id} opens it, or pr record {phase_id} --waive)"))
    if phase_execution(data):
        holds.append(("set", None))
    return holds


def _left_to_close(phase_id: str, data: dict) -> bool:
    """True while the close still has work a pass's archive would skip (code-read-0215520 C04)."""
    return bool(_left_to_close_holds(phase_id, data))


def review_phase(args: argparse.Namespace) -> None:
    if args.verdict not in REVIEW_VERDICTS:
        raise SystemExit(f"verdict must be one of: {', '.join(sorted(REVIEW_VERDICTS))}")
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    # Every check first, before anything is written: a refused pass must leave no trace.
    if args.verdict == "pass":
        _require_slices_closed(args.phase, pdir, data, f"review {args.phase} --verdict pass")
        _require_acceptance_cleared(args.phase, data)
        require_pass_record(args.phase, data, f"review {args.phase} --verdict pass", legacy_line=True)  # P125: R0, R1
        _pr_draft_advice(args.phase, data)  # advice only (v102): a branch with no PR prints advice: pr_draft=due
        to_close = _left_to_close(args.phase, data)
    if args.verdict == "changes_requested" and data.get("status") == "done":
        unmerged = _pr_open_entries(data)
        if unmerged:
            reopenable = [e for e in unmerged if e.get("state") != "closed"]
            if not reopenable:
                closed_prs = ", ".join(f"{_pr_label(e)} (closed)" for e in unmerged)
                cmd = f"gh pr reopen {unmerged[0]['url']}" if len(unmerged) == 1 else "gh pr reopen <url>"
                raise SystemExit(f"review {args.phase} --verdict changes_requested: refused -- {args.phase} is done and its PR was closed without merging "
                                 f"({closed_prs}); reopen it on GitHub first ({cmd}) and refresh with {WORKFLOW_CMD} pr sync {args.phase}, "
                                 f"then {WORKFLOW_CMD} phase reopen {args.phase} --note \"team-reported: <what>\" "
                                 f"(or {WORKFLOW_CMD} phase archive {args.phase}) -- nothing was written")
            # P52: a done phase with an open PR reopens through phase reopen (any change request, the team's or the
            # operator's), which also cuts a nested install's worktree on the PR branch; recorded here it would reopen
            # with no worktree. A done phase with no open PR is unchanged.
            open_prs = ", ".join(f"{_pr_label(e)} ({e.get('state') or 'unsynced'})" for e in reopenable)
            raise SystemExit(f"review {args.phase} --verdict changes_requested: refused -- {args.phase} is done and its PR is still open "
                             f"({open_prs}); a change request (the team's or the operator's) reopens it on the PR branch: "
                             f"{WORKFLOW_CMD} phase reopen {args.phase} --note \"team-reported: <what>\" (or \"operator-reported: <what>\"; "
                             f"pr sync {args.phase} first) -- nothing was written")
    # The fix rounds this review cycle has asked for: one per `changes_requested`. A pass ends the cycle and
    # clears the count; a reopen is itself a change request, so `_reopen_apply` starts its cycle at one.
    earlier = (data.get("review") or {}).get("fix_passes")
    fix_passes = 0 if args.verdict == "pass" else (
        (earlier if type(earlier) is int and earlier > 0 else 0) + (args.verdict == "changes_requested"))
    data["review"] = {"status": args.verdict, "reviewed_at": now_iso(), "reviewer": args.reviewer, "note": args.note}
    if fix_passes:
        data["review"]["fix_passes"] = fix_passes
    if args.verdict == "changes_requested":
        acceptance = phase_acceptance(data)
        if acceptance is not None:
            # The phase is about to change again, so the gate re-opens for the re-review.
            # `required` and the operator's note survive; the walked script does not.
            acceptance.update({"walkthrough": None, "requested_at": None, "cleared_at": None})
            acceptance.pop("words", None)
    # Verdict drives phase status so the lifecycle stays consistent.
    status_map = {"pass": "done", "changes_requested": "in_progress", "blocked": "blocked"}
    new_status = status_map[args.verdict]
    if new_status == "done":
        data["completed_at"] = now_iso()
    data["status"] = new_status
    if args.verdict == "pass" and NESTED is not None:
        # The end of the phase's host range: phase scope reads base..review_pass in the host.
        _with_host_anchors(data, {"review_pass": head_commit() or None})
        _freeze_host_review_base(data)
        if nested_repos():
            _freeze_repo_anchors(data)
    write_json(pdir / "phase.json", data)
    # Drive the phase's REVIEW slice from the same verdict so the phase and its
    # review slice never diverge (a pass no longer leaves REVIEW stuck in_progress).
    _drive_review_slice(pdir, args.verdict)
    append_event("phase_reviewed", phase=args.phase, verdict=args.verdict, reviewer=args.reviewer)
    rebuild_index_and_state()
    print(f"phase {args.phase} review: {args.verdict} (status -> {new_status})")
    if args.verdict == "changes_requested":
        print(f"create fix slices, e.g.: {WORKFLOW_CMD} slice new --phase {args.phase} --slice {args.phase}.F1 --name \"...\" --kind fix")
    elif args.verdict == "pass":
        if to_close:
            print(f"phase {args.phase} is done and stays in active/: its close comes next (`{WORKFLOW_CMD} close {args.phase}`), "
                  f"and it is archived only once the close has ended it.")
        else:
            print(f"phase {args.phase} is done and stays in active/ until it is archived: `{WORKFLOW_CMD} phase archive {args.phase}` "
                  f"(this phase), `{WORKFLOW_CMD} phase rotate` (every done phase) or `{WORKFLOW_CMD} phase archive --all` (once every active phase is done).")


def _drive_review_slice(pdir: Path, verdict: str) -> list:
    """Set the phase's `<P>.REVIEW` from a phase verdict (`review`, and `phase reopen`'s changes_requested), so the two
    never diverge. A review slice in front of an earlier PR keeps its own status and the operator's words.
    Returns `[(slice id, old status)]`."""
    slice_verdict = {"pass": "done", "changes_requested": "changes_requested", "blocked": "blocked"}[verdict]
    driven = []
    for sdir in slice_dirs(pdir):
        sdata = read_json(sdir / "slice.json")
        if sdata.get("id") == f"{pdir.name}.REVIEW":
            old = _set_slice_status(sdir, slice_verdict)
            if slice_verdict == "done" and cloud_linked():
                # a REVIEW changes no product file, so its only commit is the workflow state's, which a linked
                # checkout never makes: its commit record is written with the verdict
                closed = read_json(sdir / "slice.json")
                closed[COMMITTED_AT] = now_iso()
                write_json(sdir / "slice.json", closed)
            append_event("slice_status_changed", slice=sdata["id"], old_status=old, new_status=slice_verdict)
            driven.append((sdata["id"], old))
    return driven


def _ensure_acceptance(data: dict) -> dict:
    """The phase's acceptance block, created on demand -- this is how an adopter opts a legacy
    phase in. Inserted right after `review` so phase.json keeps reading naturally; a malformed
    block is replaced by a fresh one."""
    acceptance = phase_acceptance(data)
    if acceptance is not None:
        return acceptance
    acceptance = new_acceptance()
    ordered = {}
    for key, value in data.items():
        if key == "acceptance":
            continue
        ordered[key] = value
        if key == "review":
            ordered["acceptance"] = acceptance
    ordered.setdefault("acceptance", acceptance)
    data.clear()
    data.update(ordered)
    return acceptance


def _print_acceptance(phase_id: str, acceptance) -> None:
    print(f"phase={phase_id}")
    if acceptance is None:
        print("acceptance=none (legacy phase: no gate block, so review --verdict pass is allowed)")
        print(f"declare one with: {WORKFLOW_CMD} gate {phase_id} require | waive --note \"why\"")
        return
    for key in ("required", "requested_at", "cleared_at", "words", "note"):
        value = acceptance.get(key)
        print(f"{key}={json.dumps(value) if key == 'required' else (value or 'none')}")
    walkthrough = acceptance.get("walkthrough")
    if walkthrough:
        print("walkthrough:")
        print(walkthrough)
    else:
        print("walkthrough=none")


def cmd_gate(args: argparse.Namespace) -> None:
    """`gate <P> [require|waive|open|clear]`: declare, open, clear or show (bare) a phase's operator acceptance gate.
    `clear` needs --words, the operator's literal words, recorded beside cleared_at (a sign-off is their words).
    Orchestrator/operator command: executors never run it; an open gate STOPS the run until the operator walks it."""
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    action = args.action
    if args.walkthrough is not None and action != "open":
        raise SystemExit(f"--walkthrough belongs to open: {WORKFLOW_CMD} gate {args.phase} open --walkthrough \"...\"")
    if args.words is not None and action != "clear":
        raise SystemExit(f"--words belongs to clear: {WORKFLOW_CMD} gate {args.phase} clear --words \"<the operator's words>\"")
    if action is None:
        _print_acceptance(args.phase, phase_acceptance(data))  # show only: writes nothing
        return
    acceptance = phase_acceptance(data)
    message = None
    words = (args.words or "").strip()
    if action == "require":
        acceptance = _ensure_acceptance(data)
        acceptance["required"] = True
        event = "acceptance_required"
        message = f"phase {args.phase}: operator acceptance REQUIRED -- review --verdict pass refuses until the gate is opened and cleared"
    elif action == "waive":
        if not args.note:
            raise SystemExit(f"gate {args.phase} waive requires --note \"why this phase changes nothing the operator can see\"")
        acceptance = _ensure_acceptance(data)
        acceptance["required"] = False
        acceptance["note"] = args.note
        event = "acceptance_waived"
        message = f"phase {args.phase}: operator acceptance WAIVED -- {args.note}"
    elif action == "open":
        if acceptance is None or acceptance.get("required") is not True:
            raise SystemExit(
                f"phase {args.phase} has not declared that the operator must accept it; declare it first:\n"
                f"  {WORKFLOW_CMD} gate {args.phase} require")
        if not (args.walkthrough or "").strip():
            raise SystemExit(f"gate {args.phase} open requires --walkthrough \"the concrete script: what to open or read, what to try; for a write outside this machine, its exact text or command and where it goes\"")
        designs = [s["id"] for s in (read_json(d / "slice.json") for d in slice_dirs(pdir)) if design_stop(s)]
        if designs:  # the run goes on beside a declared design's stop: a gate over it would hide what it asks
            raise SystemExit(f"gate {args.phase} open: refused -- {', '.join(designs)} still waits for the operator's words at a "
                             f"design stop; the gate opens once they answered it -- nothing was written")
        require_pass_record(args.phase, data, f"gate {args.phase} open")  # P125: the operator walks only what the record holds
        acceptance["walkthrough"] = args.walkthrough
        acceptance["requested_at"] = now_iso()
        acceptance["cleared_at"] = None
        event = "acceptance_opened"
    else:  # clear: the operator's literal words, or nothing is written
        if not words:
            raise SystemExit(f"gate {args.phase} clear: refused -- --words \"<the operator's literal words>\" is required: a sign-off is "
                             f"their words, never a reading of them -- nothing was written")
        if acceptance is None or not acceptance.get("requested_at"):
            raise SystemExit(
                f"phase {args.phase} has no open acceptance gate (requested_at is unset); nothing to clear:\n"
                f"  {WORKFLOW_CMD} gate {args.phase} open --walkthrough \"...\"")
        acceptance["cleared_at"] = now_iso()
        acceptance["words"] = words
        if args.note:
            acceptance["note"] = args.note
        event = "acceptance_cleared"
    write_json(pdir / "phase.json", data)
    # Opening/clearing rides the existing `pending` halt -- no second halt state.
    if action in ("open", "clear"):
        status = "pending" if action == "open" else "in_progress"
        old = _set_phase_status(pdir, status)
        append_event("phase_status_changed", phase=args.phase, old_status=old, new_status=status)
    append_event(event, phase=args.phase, **({"words": words} if action == "clear" else {}))
    rebuild_index_and_state()
    if action == "open":
        print(f"phase {args.phase}: acceptance gate OPEN -- phase is pending [~]; do not start, finish, or advance past it")
        print("WALKTHROUGH (the operator walks this):")
        print(args.walkthrough)
        print(f"Then clear it with the operator's literal words: {WORKFLOW_CMD} gate {args.phase} clear --words \"...\" [--note \"what they reported\"]")
    elif action == "clear":
        print(f"phase {args.phase}: acceptance gate CLEARED with the operator's words -- phase is in_progress again; "
              f"the close records the pass: {WORKFLOW_CMD} close {args.phase}")
    else:
        print(message)
