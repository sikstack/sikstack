"""`close <P>` (v102: the close's fixed order, step by step) and the stacked PRs."""
from __future__ import annotations

import argparse
import json
import re
import shlex
from pathlib import Path

from wf_store import HOST_ROOT, NESTED, reload_nested, ROOT, shown, WORKFLOW_CMD
from wf_model import _one_line, MAIN_HOST, nested_repo_path, nested_repos, now_iso, read_json
from wf_stamp import stamp_works_files, write_json
from wf_ids import append_event, phase_execution
from wf_record import rework_line
from wf_gitio import _git, _git_available, _git_operation_in_progress, _phase_json_at_ref, _rev_parse
from wf_select import git_current_branch, phase_acceptance
from wf_section import rebuild_index_and_state
from wf_validate import validate
from wf_phases import require_phase
from wf_review import _left_to_close_holds, review_phase
from wf_card import _parallel_branch_merged
from wf_cold import archived_phase_files as cold_archived_phase_files, linked as cold_linked

from wf_repo_base import _default_branch, _is_ancestor, _repo_current_branch, _repo_default_branch
from wf_scope import _phase_scope_nested
from wf_pr import (
    latest_preview, phase_pr, _pr_branch_tip, _pr_diff_ref, _pr_entry_path, _pr_label, _pr_one_repo, _pr_read_base,
    _pr_remotes, _pr_shown_base,
)
from wf_pr_rules import pr_team_mode, pr_team_mode_for_branch
from wf_pr_sync import _pr_apply_view, _pr_since_draft, _pr_view
from wf_pr_record import _phase_scope_product_files
from wf_pr_preview import phase_previews_note, pr_body_file, preview_line, preview_match
from wf_merge import (
    _close_merge_blockers, _close_merge_branch, _close_merge_precheck, _close_mid_merge, _close_new_commits,
    _live_worktree, parallel_gate, parallel_merge_finish, _pr_checkout_of, _stale_worktree_prune,
)
from wf_discard import teardown_stop
from wf_teardown import leave_worktree
from wf_reopen import parallel_teardown
import wf_ci
import wf_land
import wf_land_batch
import wf_scratch
import wf_tmp_checkout


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cloud": (
        'cloud_linked',
        'config_read_table',
    ),
    "wf_cloud_boundary": (
        'cloud_has_capability',
    ),
}


def close_feedback_line() -> str:
    """The `feedback=on|send|off -- ...` line a real `close=done` follows (P133): config.toml's `[feedback] at_close`.
    A missing file, table or key is on (drafts sent on the operator's yes); "send" is the operator's standing word to
    send the drafts unasked; any other value, or a table that cannot be read, is on with a warning in this same line,
    never a stop."""
    on = "feedback=on -- look back over this phase's run by the pr skill's close.md (Look back)"
    try:
        value = (config_read_table(ROOT / "config.toml", "feedback") or {}).get("at_close", True)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return f"{on}; warning: config.toml's [feedback] could not be read ({str(exc)[:160]}), so it reads as on"
    if value is False:
        return "feedback=off -- [feedback] at_close = false in config.toml: ## Rework only, no drafts"
    if value == "send":
        return ("feedback=send -- look back over this phase's run by the pr skill's close.md (Look back) and send the "
                "drafts without asking ([feedback] at_close = \"send\" in config.toml)")
    if value is not True:
        return f"{on}; warning: [feedback] at_close = {value!r} is not true, false or \"send\", so it reads as on"
    return on


def _close_open_line(P: str, pdir: Path, data: dict, e: dict, passed: bool = False) -> str:
    """What the reread stop says for one unopened branch (one stop, three texts): no preview yet; a match (its
    body file's sha256 and its tip are the ones its latest `previews` entry recorded: open it, on the operator's word,
    with the title the preview showed, shell-quoted); or a body or tip changed since the preview (preview it again:
    the word was on the old one). A printed preview line names its one branch: running it re-saves no other."""
    label, branch = _pr_label(e), e.get("branch")
    state, changed, latest = preview_match(pdir, data, e)
    if state == "none":
        return (f"{label} has no preview: preview it (pr skill: Preview the branches: {preview_line(P, e)}) and show the "
                f"operator before anything is pushed (a phase that needs no PR: {WORKFLOW_CMD} pr record {P} --waive --note \"why\")")
    if state == "changed":
        return (f"{label}: {' and '.join(changed)} changed since its preview: preview it again ({preview_line(P, e)}) "
                f"and show the operator; their word on the new preview opens it")
    at = _pr_entry_path(e, data)
    where = f"in {shown(at)}: " if e.get("repo") and at is not None else ""
    body = shlex.quote(str(pr_body_file(pdir, data, e).resolve()))
    base = _pr_shown_base(e, data)
    repo_flag = f" --repo {e['repo']}" if e.get("repo") else ""
    line = (f"{label} matches its preview: on the operator's word (pr skill: Open on the word), {where}push it "
            f"(git push -u origin {branch}, never --force), open it (gh pr create --base {base} "
            f"--head {branch} --title {shlex.quote(latest['title'])} --body-file {body}: a plain PR, "
            f"never a draft), then {WORKFLOW_CMD} pr record {P}"
            f"{repo_flag} --branch {branch} --url <url>")
    if not passed:
        full, base_shown = _pr_diff_ref(at, e.get("base")) if at is not None else (None, None)
        tip = _pr_branch_tip(at, branch) if at is not None and branch else None
        if full and tip and not _is_ancestor(at, full, tip):
            line += (f" ({base_shown} moved ahead of this reviewed tip: open and record the PR at this reviewed tip first "
                     f"so {WORKFLOW_CMD} close {P} records pass while R0 holds, then take {base} in with "
                     f"{WORKFLOW_CMD} pr base-in {P}{repo_flag} --branch {branch} after pass lifts R0; never merge {base} "
                     f"by hand before pass)")
    return line


def _unrecorded_pr_stop(P: str, rerun: str) -> str:
    repo_flag = " --repo <name>" if nested_repos() else ""
    return (f"product files in scope have no PR branch recorded yet: record it ({WORKFLOW_CMD} pr branch {P}{repo_flag} "
            f"--name <branch>), or waive it ({WORKFLOW_CMD} pr record {P} --waive --note \"why\"); {rerun}")


def _branch_has_product_files(P: str, theirs: dict, execution: dict) -> bool:
    """True when an unmerged worktree phase's committed `phase.json` (`theirs`) has product files in scope."""
    if NESTED is None:
        return bool(_phase_scope_product_files(P))
    head = None
    if not nested_repos() and not (theirs.get("host_anchors") or {}).get("review_pass"):
        hb = execution.get("host_branch")
        if hb and HOST_ROOT is not None and _rev_parse(hb, cwd=HOST_ROOT):
            head = hb
    ns = argparse.Namespace(phase=P, base=None, head=head, json=True, repo=None, pathspec=False)
    out = {"files": [], "uncommitted": [], "notes": []}
    try:
        _phase_scope_nested(ns, theirs, out, [], lambda _lines: None)
    except (SystemExit, Exception):  # noqa: BLE001 - unreadable scope never crashes close
        out = {"files": []}
    return bool(out.get("files"))


def _ff_default_checkouts(entries: list, done_repos: set) -> None:
    """After a solo PR lands or a worktree tears down (non-dry-run), fast-forward each merged solo repo's clean
    default checkout currently on its default branch to origin/<default> (`--ff-only`) when behind, and print a note
    saying so (or why it was skipped when behind on a dirty or non-default checkout). Never touches a dirty checkout
    or switches branches; silent when already up to date or no origin remote."""
    for e in entries:
        repo = e.get("repo")
        if repo in done_repos or e.get("state") != "merged" or pr_team_mode(repo) != "solo":
            continue
        if repo is not None:
            reg = next((r for r in nested_repos() if r.get("name") == repo), None)
            if reg is None:
                continue
            default_path, configured = nested_repo_path(reg), reg.get("default_branch")
        else:
            default_path, configured = (MAIN_HOST if NESTED is not None else ROOT), None
        if default_path is None or not default_path.is_dir() or not _git_available(cwd=default_path):
            continue
        if "origin" not in _pr_remotes(default_path):
            continue
        default = _repo_default_branch(default_path, configured)
        if not default:
            continue
        done_repos.add(repo)
        label = repo or _pr_one_repo()
        local = _rev_parse(f"refs/heads/{default}", cwd=default_path)
        if not local:
            continue
        current = _repo_current_branch(default_path)
        got = _git(["fetch", "-q", "origin", default], cwd=default_path, check=False)
        if got.returncode != 0:
            print(f"close: skipped fast-forwarding {label}:{default} in {default_path} "
                  f"(git fetch origin {default} failed: {_one_line((got.stderr or got.stdout).strip())})")
            continue
        remote = _rev_parse(f"refs/remotes/origin/{default}", cwd=default_path)
        if not remote or local == remote:
            continue
        if not _is_ancestor(default_path, local, remote):
            print(f"close: skipped fast-forwarding {label}:{default} in {default_path} "
                  f"(local {local[:7]} is not an ancestor of origin/{default} {remote[:7]})")
            continue
        if current != default:
            print(f"close: skipped fast-forwarding {label}:{default} in {default_path} "
                  f"(checkout is on {current or 'a detached HEAD'}, not {default}; run git fetch origin {default} && "
                  f"git merge --ff-only origin/{default} once on {default})")
            continue
        op = _git_operation_in_progress(cwd=default_path)
        if op:
            print(f"close: skipped fast-forwarding {label}:{default} in {default_path} (mid-{op})")
            continue
        dirty = _git(["status", "--porcelain"], cwd=default_path, check=False).stdout.strip()
        if dirty:
            print(f"close: skipped fast-forwarding {label}:{default} in {default_path} "
                  f"(uncommitted changes; run git fetch origin {default} && git merge --ff-only origin/{default} once clean)")
            continue
        merged = _git(["merge", "--ff-only", "-q", f"origin/{default}"], cwd=default_path, check=False)
        if merged.returncode == 0:
            print(f"close: fast-forwarded {label}:{default} ({local[:7]}..{remote[:7]}) in {default_path}")
        else:
            print(f"close: skipped fast-forwarding {label}:{default} in {default_path} "
                  f"({_one_line((merged.stderr or merged.stdout).strip())})")


# --- close <P> (v102): the close's fixed order, step by step ----------------------------------------
#
# Each run computes every step's state from disk, git and gh (read-only: `gh pr view`, `gh pr checks`, and wf_ci's
# `gh run list` when a tip reads no checks), records what it read on the PR entries, runs the engine's own steps (the
# pass, merge-finish, teardown, check) and stops at the first step that needs the agent or the operator. It never flips
# a PR Ready. Its one landing (wf_land_batch): a solo repo's PR whose branch moved a detected release joins the PRs
# queued with it, each numbered above the one before on main's confirmed tip; the combined tip, checked by the last
# one's run, is pushed to main (a fast-forward), then verified. Every other PR lands by the repo's custom.
# Never `--delete-branch`, `--admin` or a force-push.

CLOSE_STEPS = ("gate", "reread", "pass", "ready", "ci", "land", "sync", "merge", "teardown", "check", "commit")
# A worktree phase's close adds `commit-pass` before `merge`: `worktree gate` reads the branch's committed record, so the
# pass (and what the close recorded with it) must be on the branch before the gate is asked.
CLOSE_STEPS_WORKTREE = (*CLOSE_STEPS[:CLOSE_STEPS.index("merge")], "commit-pass", *CLOSE_STEPS[CLOSE_STEPS.index("merge"):])


class _CloseStop(Exception):
    pass


def _close_commit_pass(P: str, pdir: Path, branch: str, dry: bool) -> tuple:
    """`(state, note)` for a worktree phase's `commit-pass`, run in its worktree on `branch`: one commit, like the stamp's,
    `git add` then `git commit --only -- <the phase folder> <the generated works/ files>`, so nothing else dirty or staged
    (the operator's files, product files) goes in or leaves the index. Nothing changed there: no commit. A git refusal
    is `("stop", why)`."""
    paths = [p for p in (str(pdir.relative_to(ROOT)), *stamp_works_files()) if (ROOT / p).exists()]
    status = _git(["status", "--porcelain", "--untracked-files=all", "--", *paths], check=False)
    if status.returncode != 0:
        return "stop", f"git status failed: {(status.stderr or status.stdout).strip()}"
    if not status.stdout.strip():
        return "done", f"nothing to commit: {branch} already holds the phase's record"
    if dry:
        return "due", f"would commit {shown(pdir)}/ plus the generated works/ files on {branch}"
    subject = f"chore(works): record {P}'s pass on its branch"
    for cmd in (["add", "--", *paths], ["commit", "--only", "-m", subject, "--", *paths]):
        proc = _git(cmd, check=False)
        if proc.returncode != 0:
            q = shlex.quote
            return "stop", (f"git {cmd[0]} failed: {(proc.stderr or proc.stdout).strip() or proc.returncode}; fix it, then commit by hand: "
                            f"git -C {q(str(ROOT))} add -- {' '.join(map(q, paths))} && git -C {q(str(ROOT))} commit --only -m {q(subject)} -- "
                            f"{' '.join(map(q, paths))}")
    return "done", (f"committed {(_rev_parse('HEAD') or 'HEAD')[:7]} {subject} -- only {shown(pdir)}/ plus the generated works/ files; "
                    f"everything else dirty or staged stayed uncommitted")


def _captured(fn, *args) -> tuple:
    """`(exit code, printed lines)` of an engine step run in-process: a refusal is its message, never raised."""
    import contextlib
    import io
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = fn(*args)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if not isinstance(exc.code, int) and exc.code:
            buf.write(str(exc.code))
    return int(code or 0), [line for line in buf.getvalue().splitlines() if line.strip()]


def _close_merge_first(P: str, execution: dict, dry: bool, rerun: str) -> tuple:
    """`(stop_step, state, note, passed, verified)` for close in the default checkout while the phase's branch is not
    merged there and no merge is in progress: checks that the branch holds the pass its close committed past `land`
    (each PR merged, or a team repo's ready with green or no CI), this checkout is on the default branch, `worktree
    gate` reads GATE OPEN, and no merge blockers sit in the checkout; then verifies any pending solo landing records
    before making the merge (wf_merge._close_merge_branch); else a stop, nothing touched. `passed`: the branch holds
    the pass. `("merge", "done", note, passed, verified)`: the walk goes on with the merged phase."""
    branch = execution.get("branch")
    theirs = _phase_json_at_ref(branch, P)
    theirs = theirs if isinstance(theirs, dict) else {}
    passed = (theirs.get("review") or {}).get("status") == "pass" and theirs.get("status") == "done"
    block = phase_pr(theirs)
    team_mode = pr_team_mode_for_branch(branch)
    verified = []
    live = [] if block is None or isinstance(block.get("waived"), dict) else [
        e for e in block["branches"] if e.get("state") != "merged" and not (
            team_mode(e.get("repo")) == "team" and e.get("state") == "ready" and e.get("ci") in ("green", "none"))]
    unrecorded = (passed and block is not None and not isinstance(block.get("waived"), dict)
                  and not block["branches"] and _branch_has_product_files(P, theirs, execution))
    if not passed or live or unrecorded:
        why = (f" once {', '.join(map(_pr_label, live))} landed" if live else
               " once its PR is recorded and landed (or waived)" if unrecorded else "")
        return "merge", "stop", (f"in this phase's worktree: {WORKFLOW_CMD} close {P} there (it commits the pass on {branch}"
                                 f"{why}); then {WORKFLOW_CMD} close {P} here, which makes the merge"), passed, verified
    current, default = git_current_branch(), re.sub(r"^origin/", "", _default_branch() or "")
    if not default or current != default:
        return "merge", "stop", (f"this checkout is on {current or 'a detached HEAD'}, not the default branch {default or '(none resolves)'}, "
                                 f"and close merges {branch} only into that: ask the operator before switching; {rerun}. Nothing was touched"), passed, verified
    code, out = _captured(parallel_gate, argparse.Namespace(phase=P, branch_ref=None, main_ref=None))
    gate = next((x for x in out if x.startswith("GATE ")), f"no GATE line (exit {code}): {' '.join(out)[:300]}")
    if gate != "GATE OPEN":
        return "merge", "stop", f"worktree gate {P} reads {gate}: never merge past it; {rerun} once it reads GATE OPEN. Nothing was touched", passed, verified
    blockers, _restore, _kept, failed = _close_merge_blockers(branch)
    if failed or blockers:
        return "merge", *_close_merge_branch(P, branch, f"merge({P}): {theirs.get('name')}", dry, rerun), passed, verified
    if block is not None and not isinstance(block.get("waived"), dict):
        for e in block["branches"]:
            if e.get("state") != "merged" or team_mode(e.get("repo")) != "solo":
                continue
            try:
                held_pairs, _why = wf_land.verify_merged(_pr_entry_path(e, theirs), e.get("url") or "",
                                                         wf_land.url_number(e.get("url")), e.get("merge_sha"), fetch=not dry)
            except wf_land.LandStop as exc:
                return "land", "stop", f"{exc.do}; {rerun}", passed, verified
            if held_pairs:
                verified.append(f"{_pr_label(e)} holds {', '.join(p['new'] for p in held_pairs)} once on its base")
    return "merge", *_close_merge_branch(P, branch, f"merge({P}): {theirs.get('name')}", dry, rerun), passed, verified


def cmd_close(args: argparse.Namespace) -> int:
    """`close <P> [--dry-run]`: walk CLOSE_STEPS (a worktree phase: CLOSE_STEPS_WORKTREE) for an accepted phase; one
    `step=<name> state=done|due|skipped|stop` line each, then `stop=<name> do=<what>` or `close=done`; a real
    `close=done` (not --dry-run) follows one `rework=` line (wf_record.rework_line), then one `feedback=on|send|off` line
    (close_feedback_line). Refused (exit 1, nothing
    written): a required gate not cleared with the operator's words, or a waived or legacy gate's phase whose review
    has not passed. --dry-run reads and prints, and writes nothing (the engine's own steps print due)."""
    P, dry = args.phase, args.dry_run
    pdir = require_phase(P)
    path = pdir / "phase.json"
    rerun = f"then {WORKFLOW_CMD} close {P}"
    # P105: mid-merge with a hand conflict, the phase's own phase.json may hold conflict markers: stop before reading it.
    early = _close_merge_precheck(P, rerun)
    if early is not None:
        committed = _phase_json_at_ref("HEAD", P)
        held = isinstance(committed, dict) and (committed.get("review") or {}).get("status") == "pass" and committed.get("status") == "done"
        for name in CLOSE_STEPS_WORKTREE if isinstance(committed, dict) and phase_execution(committed) else CLOSE_STEPS:
            print(f"step={name} state={'stop' if name == 'merge' else 'done' if held and name == 'pass' else 'due'}")
        print(f"stop=merge do={early}")
        return 0
    data = read_json(path)
    execution, made, verified_landed = phase_execution(data), "", []
    if (execution and not cold_linked() and _git_available() and _git_operation_in_progress() is None
            and git_current_branch() != execution.get("branch") and not _parallel_branch_merged(execution)):
        # The default checkout, the branch not merged: main's copy of the phase is stale, so close makes the merge first.
        stop_step, state, made, held, verified_landed = _close_merge_first(P, execution, dry, rerun)
        if state != "done":
            prefix = "; ".join(verified_landed) + "; " if verified_landed else ""
            for name in CLOSE_STEPS_WORKTREE:
                print(f"step={name} state={state if name == stop_step else 'done' if held and name in ('pass', 'commit-pass') else 'due'}"
                      + (f" -- {made}" if name == stop_step and state == "due" else ""))
            print(f"stop={stop_step} do={prefix}{made}" if state == "stop" else
                  f"stop=merge do=a dry run reads no further: {WORKFLOW_CMD} close {P} makes this merge, then walks the merged phase")
            return 0
        reload_nested()
        data = read_json(path)
    steps = CLOSE_STEPS_WORKTREE if phase_execution(data) else CLOSE_STEPS
    acceptance = phase_acceptance(data)
    passed = (data.get("review") or {}).get("status") == "pass" and data.get("status") == "done"
    words = ((acceptance or {}).get("words") or "").strip()
    if acceptance is not None and acceptance.get("required") is None:
        raise SystemExit(f"close {P}: refused -- the acceptance gate is undeclared ({WORKFLOW_CMD} gate {P} require | waive --note \"why\") -- nothing was written")
    required = bool(acceptance and acceptance.get("required") is True)
    if required and not (acceptance.get("cleared_at") and (words or passed)):
        raise SystemExit(f"close {P}: refused -- the acceptance gate is required and not cleared with the operator's words; once they "
                         f"accept: {WORKFLOW_CMD} gate {P} clear --words \"<their literal words>\" -- nothing was written")
    if not required and not passed:
        raise SystemExit(f"close {P}: refused -- with the gate {'waived' if acceptance else 'absent (a legacy phase)'} the close needs the "
                         f"review's pass first: {WORKFLOW_CMD} review {P} --verdict pass -- nothing was written")
    states = []
    preview_note = None

    def done(name, state="done", note=""):
        states.append((name, state, note))

    def stop(name, do):
        states.append((name, "stop", ""))
        raise _CloseStop(f"stop={name} do={do}")

    def entries_of(d):
        block = phase_pr(d)
        return [] if block is None or isinstance(block.get("waived"), dict) else list(block["branches"])

    def mark(d):  # the entries as recorded, synced_at aside: a read that moved nothing writes nothing
        return json.dumps([{k: v for k, v in e.items() if k != "synced_at"} for e in entries_of(d)], sort_keys=True)

    def save(d, before):
        if not dry and mark(d) != before:
            write_json(path, d)
            append_event("pr_synced", phase=P, entries=[{"repo": e.get("repo"), "branch": e.get("branch"), "state": e.get("state")}
                                                        for e in entries_of(d)])

    try:
        done("gate", "done" if required else "skipped",
             (f"cleared with the words {words!r}" if words else "cleared before v102, with no words recorded") if required
             else ("waived" if acceptance else "no gate (legacy)"))
        entries = entries_of(data)
        if not entries and passed and any(k == "pr" for k, _ in _left_to_close_holds(P, data)):
            stop("reread", _unrecorded_pr_stop(P, rerun))
        unopened = [e for e in entries if not e.get("url")]
        if unopened:  # nothing opens before the word; a branch opens only while it matches its preview
            if cloud_has_capability("phase_previews") is False and any(
                (latest_preview(data, e) or {}).get("rel_path") for e in unopened
            ):
                preview_note = phase_previews_note()
            stop("reread", "; ".join(_close_open_line(P, pdir, data, e, passed=passed) for e in unopened) + f"; {rerun}")
        views, now, before = {}, now_iso(), mark(data)
        for e in entries:
            view, why = _pr_view(e, data)
            if why is not None:
                stop("reread", f"{_pr_label(e)} could not be read ({why}); fix gh, {rerun}")
            views[(e.get("repo"), e.get("branch"))] = view
            _pr_apply_view(e, view, now)
            wf_land_batch.adopt(e, view, _pr_entry_path(e, data))  # a waiting batch's own push is no change
        save(data, before)
        closed = [e for e in entries if e.get("state") == "closed"]
        if closed:
            stop("reread", f"{', '.join(map(_pr_label, closed))} was closed without merging: report it to the operator (reopen it on "
                           f"GitHub, {rerun}; or phase archive {P}, which archives it with advice)")
        changed = [e for e in entries if e.get("state") != "merged"
                   and _pr_since_draft(e, views[(e.get("repo"), e.get("branch"))], e.get("state") == "draft") != "yes"]
        if changed:
            stop("reread", "; ".join(f"{_pr_label(e)} {'has no recorded state' if not e.get('head') else 'changed since pr record read it'}: "
                                     f"read it (gh pr view {e['url']} --json title,body,commits,reviews,comments) by the pr skill's "
                                     f"close.md; {_close_new_commits(P, e, data)}; "
                                     f"when nothing there stops the close, re-record it: {WORKFLOW_CMD} pr record {P}"
                                     f"{' --repo ' + e['repo'] if e.get('repo') else ''} --branch {e.get('branch')} --url {e['url']}"
                                     for e in changed) + f"; {rerun}")
        done("reread", "done" if entries else "skipped", "unchanged since pr record read it" if entries else "no PR")
        if passed:
            done("pass")
        elif dry:
            done("pass", "due", f"would record: {WORKFLOW_CMD} review {P} --verdict pass")
        else:
            code, out = _captured(review_phase, argparse.Namespace(phase=P, verdict="pass", reviewer="close", note=None))
            if code:
                stop("pass", f"the pass was refused: {' '.join(out)}")
            data = read_json(path)
            done("pass", "done", "; ".join(x for x in out if x.startswith(("advice:", "pr:", "acceptance:"))) or "recorded")
        entries = entries_of(data)
        if not entries and any(k == "pr" for k, _ in _left_to_close_holds(P, data)):
            stop("ready", _unrecorded_pr_stop(P, rerun))
        drafts = [e for e in entries if e.get("state") == "draft"]
        if len(drafts) == 1:
            stop("ready", f"gh pr ready {drafts[0]['url']}; {rerun}")
        if drafts:  # one command per line, each run alone: the guard passes a close line only as the whole command
            stop("ready", "run each line below alone, as its own command:\n"
                          + "\n".join(f"gh pr ready {e['url']}" for e in drafts) + f"\n{rerun}")
        done("ready", "done" if entries else "skipped")
        live, before, detail = [e for e in entries if e.get("state") != "merged"], mark(data), {}
        for e in live:  # wf_ci: a fresh tip on a branch with runs reads pending, never "no CI"
            view = views.get((e.get("repo"), e.get("branch")))
            e["ci"], detail[id(e)] = wf_land_batch.carrier_ci(e, _pr_entry_path(e, data), view) or wf_ci.pr_ci(e, data, view)
        save(data, before)
        red = [e for e in live if e["ci"] == "red"]
        if red:
            stop("ci", f"CI is red on {', '.join(map(_pr_label, red))}: the phase is done, so on the operator's word: {WORKFLOW_CMD} "
                       f"phase reopen {P} --note \"operator-reported: CI red: <checks>\" (gh pr checks <url> names them)")
        torn = [e for e in live if detail[id(e)] == wf_ci.CONFLICT]
        if torn:  # GitHub starts no pull_request run on a conflicting PR: waiting would never end
            stop("ci", "; ".join(f"{_pr_label(e)} conflicts with its base, so GitHub starts no pull_request run on its tip and "
                                 f"no check confirms it: take the base in ({WORKFLOW_CMD} pr base-in {P}"
                                 f"{' --repo ' + e['repo'] if e.get('repo') else ''} --branch {e.get('branch')}), push it, "
                                 f"re-record it ({WORKFLOW_CMD} pr record {P}{' --repo ' + e['repo'] if e.get('repo') else ''} "
                                 f"--branch {e.get('branch')} --url {e['url']})" for e in torn) + f"; {rerun}")
        waiting = [e for e in live if e["ci"] in ("pending", "unknown")]
        if waiting:  # a runless tip first says why and when it clears: --watch exits at once while no run is listed
            def pending_text(e):
                d = detail[id(e)]
                if d.startswith("no run on its tip"):
                    lead = f"{_pr_label(e)}: {d}; a run GitHub lists before then is waited on: "
                elif d:
                    lead = f"{_pr_label(e)}: {d}; "
                else:
                    lead = ""
                return f"{lead}gh pr checks {e['url']} --watch --fail-fast (pending or unread)"
            unread = lambda e: f"{_pr_label(e)}: its CI could not be read ({detail[id(e)]}): fix gh"
            stop("ci", "; ".join(unread(e) if e["ci"] == "unknown" else pending_text(e) for e in waiting) + f"; {rerun}")
        done("ci", "done" if live else "skipped",
             ", ".join(f"{_pr_label(e)} {e['ci']}" + (f" ({detail[id(e)]})" if e["ci"] == "none" and detail[id(e)] else "")
                       for e in live))
        modes = {id(e): pr_team_mode(e.get("repo")) for e in live}
        unknown = [e for e in live if modes[id(e)] is None]
        if unknown:
            stop("land", "; ".join(f"record whether {e.get('repo') or _pr_one_repo()} is solo or team: {WORKFLOW_CMD} pr team"
                                   f"{' --repo ' + e['repo'] if e.get('repo') else ''}, then --record solo|team --evidence \"...\" "
                                   f"as the walkthrough's accepted detection line says (nothing signed: ask)" for e in unknown))
        landed, hand, waits, solo_landed, ff_done = list(verified_landed), [], [], False, set()

        def land_stop(msg: str) -> None:
            if not dry and solo_landed:
                _ff_default_checkouts(entries, ff_done)
            prefix = "; ".join(landed) + "; " if landed else ""
            stop("land", f"{prefix}{msg}")

        for e in entries:  # a merged solo PR: an engine landing of it left unverified is finished (wf_land step 5)
            if e.get("state") != "merged" or pr_team_mode(e.get("repo")) != "solo":
                continue
            try:
                held, _why = wf_land.verify_merged(_pr_entry_path(e, data), e.get("url") or "",
                                                   wf_land.url_number(e.get("url")), e.get("merge_sha"), fetch=not dry)
            except wf_land.LandStop as exc:
                land_stop(f"{exc.do}; {rerun}")
            if held:
                landed.append(f"{_pr_label(e)} holds {', '.join(p['new'] for p in held)} once on its base")
        for e in (e for e in live if modes[id(e)] == "solo"):  # 0.51.0: a moved release lands by the engine (wf_land)
            lower = _stack_lower(e, entries, data, views.get((e.get("repo"), e.get("branch"))))
            if lower is not None:  # P144: bottom-up -- an upper entry of this phase's stack waits for its retarget
                waits.append((e, lower))
                continue
            at = _pr_entry_path(e, data)
            moved = wf_land.moved_releases(at, e.get("branch"), e.get("base"))
            if not moved:  # the engine does not land it: the close stops here, and so does a dry run
                if not dry:  # the head rule first (wf_land_batch step 2); a dry run fetches nothing, so reads it not
                    try:
                        wf_land_batch.unlanded(at, views.get((e.get("repo"), e.get("branch"))) or {}, e["url"],
                                               e.get("branch"), e.get("base"))
                    except wf_land.LandStop as exc:
                        land_stop(f"{exc.do}; {rerun}")
                hand.append(e)
            elif dry:
                landed.append(f"would land {_pr_label(e)} (its branch moved a release), numbered above its base")
            else:
                def pushed(sha, e=e):  # the engine's own push re-records the head, so a rerun's reread reads it unchanged
                    was = mark(data)
                    e["head"] = sha
                    save(data, was)
                before = mark(data)
                try:
                    got = wf_land_batch.land(at, e.get("repo"), e.get("repo") or _pr_one_repo(), e["url"], e.get("base"),
                                             on_push=pushed, ci=e.get("ci"), phase=P)
                except wf_land.LandStop as exc:
                    again = (f"re-record it once pushed: {WORKFLOW_CMD} pr record {P}{' --repo ' + e['repo'] if e.get('repo') else ''}"
                             f" --branch {e.get('branch')} --url {e['url']}; " if exc.repush else "")
                    land_stop(f"{exc.do}; {again}{rerun}")
                _pr_apply_view(e, got["view"], now_iso())
                save(data, before)
                solo_landed = True
                landed.append(f"landed {_pr_label(e)} as {got['version']} (merge {got['merge'][:7]} on {got['base']})")
        if not dry and solo_landed:
            _ff_default_checkouts(entries, ff_done)
        if hand or waits:
            told, steps = list(landed) + [
                f"would read the head rule for {_pr_label(e)} on a fetched origin/{e.get('base')} (its head fetched as "
                f"pull/<n>/head when missing), then land it by its repo's custom" if dry else
                f"land {_pr_label(e)} by its repo's custom (its CLAUDE.md, AGENTS.md or CONTRIBUTING; none stated: "
                f"gh pr merge {e['url']} with the repo's one allowed method)" for e in hand], []
            for e, lower in waits:
                what, todo = _stack_wait(P, e, lower, data)
                told.append(what)
                steps += todo
            if steps:  # one command per line, each run alone, as the ready stop prints them
                stop("land", "; ".join(told) + "; run each line below alone, as its own command:\n" + "\n".join(steps) + f"\n{rerun}")
            stop("land", "; ".join(told) + f"; {rerun}")
        live = [e for e in entries if e.get("state") != "merged"]
        if dry and landed:
            done("land", "due", "; ".join(landed))
        else:
            done("land", "done" if entries and not live else "skipped",
                 "; ".join(landed + (["the team merges"] if live else [])) or ("" if entries else "no PR"))
        done("sync", "done" if entries else "skipped", "recorded what gh read" if entries else "")
        execution = phase_execution(data)
        if not execution:
            done("merge", "skipped")
            done("teardown", "skipped")
        elif cold_linked():  # 0.14.0: a leased phase's record is sikstack's, so nothing is committed on its branch or merged
            done("commit-pass", "skipped", "a linked checkout: sikstack holds the record")
            done("merge", "skipped", "nothing to merge in cloud mode")
            if git_current_branch() == execution.get("branch"):  # the phase's own checkout: it cannot remove itself
                if dry:
                    done("teardown", "due", f"from the default checkout: {WORKFLOW_CMD} close {P} there")
                else:
                    stop("teardown", f"this phase checkout cannot remove itself: {leave_worktree()}; then in the default checkout "
                                     f"{WORKFLOW_CMD} close {P}, whose teardown step releases the lease")
            elif not (execution.get("worktree") or execution.get("host_worktree")):
                done("teardown")
            elif dry:
                done("teardown", "due")
            else:
                code, out = _captured(parallel_teardown, argparse.Namespace(phase=P, discard_ignored=False))
                if code:
                    stop("teardown", f"{teardown_stop(out, WORKFLOW_CMD, P)}; {rerun}")
                done("teardown", "done", next((x for x in out if x.startswith("lease released")), ""))
        else:
            branch = execution.get("branch")
            on_branch = git_current_branch() == branch
            if on_branch:
                state, note = _close_commit_pass(P, pdir, branch, dry)
                if state == "stop":
                    stop("commit-pass", f"{note}; {rerun}")
                done("commit-pass", state, note)
            else:
                done("commit-pass", "skipped", "the main checkout: the close in the phase's worktree commits it")
            message = f"merge({P}): {data.get('name')}"
            merge_it = (f"{leave_worktree()}; in the main checkout: {WORKFLOW_CMD} close {P}, which makes the merge of {branch} "
                        f"(a GATE CLOSED from worktree gate {P} stops it)")
            if on_branch:
                stop("merge", f"the pass is committed on {branch}; {merge_it}")
            state, note = _close_mid_merge(P, branch, message, dry, rerun)  # P105: re-run mid-merge in the main checkout
            if state == "stop":
                stop("merge", note)
            if state != "due" and not _parallel_branch_merged(execution):
                stop("merge", f"in this phase's worktree: {rerun} there (it commits the pass on {branch}); then {merge_it}")
            note = note or made
            if dry:
                done("merge", "due", note)
            else:
                reload_nested()
                code, out = _captured(parallel_merge_finish, argparse.Namespace())
                if code:
                    stop("merge", " ".join(out))
                done("merge", "done", note)
            if not (execution.get("worktree") or execution.get("host_worktree")):
                done("teardown")
            elif dry:
                done("teardown", "due")
            else:
                code, out = _captured(parallel_teardown, argparse.Namespace(phase=P, discard_ignored=False))
                if code:
                    stop("teardown", f"{teardown_stop(out, WORKFLOW_CMD, P)}; {rerun}")
                done("teardown", "done", next((x for x in out if x.startswith("discarded ")), ""))
        if not dry and entries:
            _ff_default_checkouts(entries, ff_done)
        swept = wf_scratch.sweep(P, dry)  # P156: the phase's leftover scratch worktrees under the temp root
        if dry:
            done("check", "due", swept)
        else:
            rebuild_index_and_state()
            code, out = _captured(validate)
            if code:
                stop("check", f"fix what check names: {' '.join(out)[:600]}; {rerun}")
            done("check", note=swept)
        dirty = None if cloud_linked() or not _git_available() else \
            _git(["status", "--porcelain", "--", "works"], check=False).stdout.strip()
        if dirty:
            stop("commit", "stop what the phase started (pr skill close.md: Clean up), then one workflow commit holding the close's "
                           "records (the commit skill)")
        done("commit", "done" if dirty == "" else "skipped")
        last = "close=done"
    except _CloseStop as exc:
        last = str(exc)
    for name in steps[len(states):]:  # after a stop, a step whose work is recorded reads done: a phase's pass, the merge just made
        states.append((name, "done", made) if name == "merge" and made else (name, "done" if name == "pass" and passed else "due", ""))
    for name, state, note in states:
        print(f"step={name} state={state}" + (f" -- {note}" if note else ""))
    if preview_note:
        print(preview_note)
    if last == "close=done" and not dry:
        print(rework_line(pdir))
        print(close_feedback_line())
    print(last)
    return 0


# --- stacked PRs (P52): a phase's PR based on another open PR's branch ---------------------------

def _pr_archived_phase_data() -> list:
    """Every archived phase.json, read cheaply (an evicted one through its cache copy); an unreadable one is
    skipped, never fatal."""
    out = []
    for _name, readable in cold_archived_phase_files():
        try:
            data = read_json(readable) if readable is not None else None
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            out.append(data)
    return out


def _pr_lower_merged_record(phases: list, repo, branch: str) -> bool:
    """True when some phase's `pr` block (active or archived) records `(repo, branch)` with state=merged."""
    for data in phases:
        block = phase_pr(data)
        if block and any(e.get("repo") == repo and e.get("branch") == branch and e.get("state") == "merged"
                         for e in block["branches"]):
            return True
    return False


def _pr_stack_check(phase_id: str, phase: dict, entry: dict, lower_phases) -> tuple:
    """`(lower, steps)` for one stacked entry needing action, else None: `merged` (a phase records the base
    branch merged, or its tip -- not the default tip itself -- is an ancestor of the default's tip), `gone`
    (no local or origin ref of the base), `moved` (the base's tip is not in the dependent branch). Local refs
    only, never the network. `lower_phases` is a zero-argument callable giving active + archived phase data."""
    branch = entry.get("branch")
    if not branch or entry.get("state") == "merged":
        return None
    path = _pr_entry_path(entry, phase)
    if path is None or not Path(path).is_dir() or not _git_available(cwd=path):
        return None
    repo = entry.get("repo")
    reg = next((r for r in nested_repos() if r.get("name") == repo), None) if repo else None
    default = _repo_default_branch(path, reg.get("default_branch") if reg else None)
    base = _pr_read_base(path, entry.get("base"))
    if not default or not isinstance(base, str) or not base or base == default:
        return None
    default_tip = next((r for r in (f"origin/{default}", default)
                        if _rev_parse(f"refs/{'remotes/' if r.startswith('origin/') else 'heads/'}{r}", cwd=path)), None)
    base_tip = _pr_branch_tip(path, base)
    merged = _pr_lower_merged_record(lower_phases(), repo, base)
    if not merged and base_tip and default_tip:
        merged = (_rev_parse(base_tip, cwd=path) != _rev_parse(default_tip, cwd=path)
                  and _is_ancestor(path, base_tip, default_tip))
    # P144: the steps run in the worktree holding the branch, else in a temporary one they add and remove (a fixed name
    # in the OS temp folder, wf_tmp_checkout.step_path): never a switch of the checkout the phase works in
    where, tmp = _pr_checkout_of(path, branch), wf_tmp_checkout.step_path(path, branch)
    prune, where = _stale_worktree_prune(path, where), _live_worktree(where)
    own = where is None or where.resolve() == tmp.resolve()  # a temporary one an earlier run left is still ours to drop
    git = f"git -C {where or shlex.quote(str(tmp))}"
    add = "" if where else f"{prune}git -C {path} worktree add {shlex.quote(str(tmp))} {branch}; "
    drop = f"; git -C {path} worktree remove {shlex.quote(str(tmp))}" if own else ""
    repo_flag = f" --repo {repo}" if repo else ""
    if merged or base_tip is None:
        url = entry.get("url")
        steps = [f"git -C {where or path} fetch origin", f"{add}{git} merge --no-ff origin/{default}", f"{git} push{drop}"]
        if url:
            m = re.search(r"/pull/(\d+)", url)
            steps.append(f"gh pr edit {m.group(1) if m else url} --base {default}")
        steps.append(f"{WORKFLOW_CMD} pr branch {phase_id}{repo_flag} --name {branch} --base {default}")
        return ("merged" if merged else "gone"), "; ".join(steps)
    dep_tip = _pr_branch_tip(path, branch)
    if dep_tip is None:
        return None
    # moved: the base's origin copy or its local branch holds commits the dependent lacks; merge the origin
    # copy when it is the one ahead (a teammate's push), else the local branch (an unpushed lower fix)
    ahead = [ref for full, ref in ((f"refs/remotes/origin/{base}", f"origin/{base}"), (f"refs/heads/{base}", base))
             if _rev_parse(full, cwd=path) and not _is_ancestor(path, ref, dep_tip)]
    if not ahead:
        return None
    return "moved", f"{add}{git} merge --no-ff {ahead[0]}; {git} push{drop}"


def _stack_lower(entry: dict, entries: list, data: dict, view):
    """The entry of this phase, in `entry`'s repo, that `entry` is stacked on: its recorded base or its base on GitHub
    (`view`'s baseRefName) names that entry's branch. The close lands only an entry stacked on none of them, so a
    stack lands bottom-up, and an upper entry never lands onto its lower branch (P144); independent entries keep their
    recorded order."""
    bases = {_pr_read_base(_pr_entry_path(entry, data), entry.get("base")), (view or {}).get("baseRefName")}
    return next((o for o in entries if o is not entry and o.get("repo") == entry.get("repo") and o.get("branch") in bases), None)


def _stack_wait(P: str, entry: dict, lower: dict, data: dict) -> tuple:
    """`(what, steps)` for an upper entry the land step holds back: while its lower entry is open, it waits for that
    one; once the lower reads merged, the `pr_stack=` retarget (merge the default branch in, in the worktree holding the
    branch or a temporary one, push, `gh pr edit --base`, `pr branch --base`) and its re-record, one command each."""
    what = f"{_pr_label(entry)} is stacked on {_pr_label(lower)}"
    if lower.get("state") != "merged":
        return f"{what}: it waits until that one lands", []
    hit = _pr_stack_check(P, data, entry, lambda: [data])
    repo_flag = f" --repo {entry['repo']}" if entry.get("repo") else ""
    record = f"{WORKFLOW_CMD} pr record {P}{repo_flag} --branch {entry.get('branch')} --url {entry['url']}"
    if hit is None or hit[0] not in ("merged", "gone"):  # the base re-recorded already: GitHub's is left
        m = re.search(r"/pull/(\d+)", entry.get("url") or "")
        path = _pr_entry_path(entry, data)
        default = _repo_default_branch(path, next((r.get("default_branch") for r in nested_repos() if r.get("name") == entry.get("repo")), None))
        return (f"{what}, now merged: retarget it on GitHub too, then re-record it",
                [f"gh pr edit {m.group(1) if m else entry.get('url')} --base {default}", record])
    return f"{what}, now merged: retarget it onto the default branch, then re-record it once pushed", [*hit[1].split("; "), record]


def pr_stack_items(phases: list) -> list:
    """`[(phase_id, entry, base, lower, steps)]` for every stacked PR entry (a URL or a branch, base not the
    repo's default) of every active phase given (done or not) whose lower PR merged, vanished or moved.
    A missing checkout, a git error or an unreadable phase skips that entry silently."""
    cache = {}

    def lower_phases():
        if "all" not in cache:
            cache["all"] = [p for p in phases if isinstance(p, dict)] + _pr_archived_phase_data()
        return cache["all"]

    items = []
    for phase in phases:
        block = phase_pr(phase)
        if block is None or isinstance(block.get("waived"), dict):
            continue
        for entry in block["branches"]:
            if not (entry.get("url") or entry.get("branch")):
                continue
            try:
                hit = _pr_stack_check(phase.get("id"), phase, entry, lower_phases)
            except Exception:  # noqa: BLE001 - one entry's git trouble never stops `next`
                hit = None
            if hit:
                items.append((phase.get("id"), entry, _pr_shown_base(entry, phase), hit[0], hit[1]))
    return items


def pr_stack_lines(index: dict) -> list:
    """`next`'s `pr_stack=<P> <label> base=<lower> lower=merged|gone|moved -- <steps>` lines, for every active
    phase in index.json (done or not). Merge, never rebase; never a force-push; never the network."""
    phases = []
    for p in index.get("active_phases", []):
        try:
            phases.append(read_json(ROOT / p["path"] / "phase.json"))
        except (OSError, ValueError, KeyError):
            continue
    return [f"pr_stack={pid} {_pr_label(e)} base={base} lower={lower} -- {steps}" for pid, e, base, lower, steps in pr_stack_items(phases)]
