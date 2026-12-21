"""`pr base-in`, `pr record`, the pass record (its ranges, config and refusals) and the PR lines `next` prints."""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys

import wf_release
from wf_store import HOST_ROOT, NESTED, ROOT, WORKFLOW_CMD
from wf_model import _one_line, ACTIVE, nested_repos, now_iso, read_json
from wf_stamp import engine_mutation, write_json
from wf_ids import append_event
from wf_gitio import _git, _git_operation_in_progress, _rev_parse
from wf_select import acceptance_gate_is_open, phase_acceptance
from wf_section import rebuild_index_and_state
from wf_phases import require_phase
import wf_record
import wf_record_git
import wf_fast_check
import wf_tmp_checkout

from wf_repo_base import _is_ancestor, _phase_repo_store, _repo_current_branch
from wf_scope import phase_scope
from wf_pr import (
    _ensure_pr, latest_preview, phase_pr, PR_BRANCH_OPTIONAL_KEYS, _pr_diff_ref, PR_PREVIEW_DUE, _pr_entry_path, _pr_label,
    _pr_one_repo, _pr_read_base, _pr_remotes, _pr_shown_base, _pr_target, _pr_tracked_changes, _pr_url_ok,
)
from wf_pr_preview import preview_line
from wf_pr_sync import _gh, _json_or_none, PR_DRAFT_FIELDS, PR_DRAFT_KEYS, _pr_apply_view, _pr_draft_state, _pr_gh_state


def _base_in_abort(path: Path, repo, files: list, why: str, ref: str) -> tuple:
    """Abort the merge `pr base-in` started (`git merge --abort`), list what stopped it, return `(1, 'aborted')`."""
    _git(["merge", "--abort"], cwd=path, check=False)
    for f in files:
        print(f"conflict={f}")
    print(f"result=aborted -- {why}; the merge was aborted ({'tree clean' if not _pr_tracked_changes(path, repo) else 'TREE NOT CLEAN'}, "
          f"HEAD unmoved): resolve it by hand (git -C {shlex.quote(str(path))} merge {ref}), or stop for the operator")
    return 1, "aborted"


def cmd_pr_base_in(args: argparse.Namespace) -> int:
    """Take a recorded PR branch's base in: fetch it, `git merge` it into the branch (never a rebase, never a push), and
    number a release the branch moved against the base in one release folder (wf_release.renumber: its version file's
    `version` and its changelog's entry order, no other file or line) before committing the merge; a branch already
    holding its base whose number the rule changes gets one `chore(release): <new>` commit. Every check runs before the first
    write; when one release folder settles cleanly and other files also conflict, a persistent checkout writes and stages
    the settled release files and leaves only those other conflicts in progress (`result=conflicts`, exit 1), while a
    temporary worktree prints the release numbering and aborts clean (`result=aborted`, exit 1). More than one folder to
    settle, non-release-only conflicts, a release file it does not settle (not UTF-8 with LF endings) and any error once
    the merge started abort the merge and list why (exit 1); uncommitted tracked changes
    are refused before anything. Runs where the branch is checked out, else in a temporary worktree removed after (P144,
    wf_tmp_checkout): never a switch. The orchestrator runs it before each review dispatch (do-whole-phase
    reference/review.md). A carved repo whose carved branches have no PR yet takes it on the working branch only
    (`_pre_pr_working`; the next `pr carve` rebuilds them on it). It never moves releases into `changelog/` (the landing does,
    wf_release's module text): a changelog it leaves above wf_release.WARN_LINE (the read kind's near line, wf_caps) beside an archive gets one
    warning line. After a real merge it runs the repo's fast check there (`_base_in_checks`)."""
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    target = _pr_target(data, args.repo, "pr base-in")
    path = target["path"]
    block = phase_pr(data)
    mine = [e for e in (block["branches"] if block else []) if e.get("repo") == target["repo"]]
    entries = [e for e in mine if args.branch is None or e.get("branch") == args.branch]
    current = _repo_current_branch(path)
    working = _pre_pr_working(args, target, path, mine, current)
    if working is not None:
        entries = [working]
    if not entries:
        carved = [e["branch"] for e in mine if isinstance(e.get("carved_from"), dict)]
        hint = (f"its carved branches are its PR branches now: --branch {' | '.join(carved)}" if carved
                else f"{WORKFLOW_CMD} pr branch {args.phase} records one")
        raise SystemExit(f"pr base-in {args.phase}: no recorded PR branch{' ' + args.branch if args.branch else ''} in {target['label']} "
                         f"({hint}) -- nothing was changed")
    entry = next((e for e in entries if e.get("branch") == current), entries[0] if len(entries) == 1 else None)
    if entry is None:
        raise SystemExit(f"pr base-in {args.phase}: several recorded branches ({', '.join(e['branch'] for e in entries)}); "
                         f"pass --branch -- nothing was changed")
    branch, base, declared = entry["branch"], _pr_read_base(path, entry["base"]), wf_release.declared(args.release)
    if current == branch:
        code, info = base_in(path, target["repo"], target["label"], branch, base, declared, fetch=not args.no_fetch,
                             leave_conflicts=True)
        checks = _base_in_checks(path, target, branch, False) if info["result"] == "merged" else 0
    else:
        # P144: a branch checked out elsewhere takes its base in there; one checked out nowhere in a temporary worktree,
        # removed after (an abort too): the working checkout never switches
        with wf_tmp_checkout.checkout(path, branch) as where:
            temporary = wf_tmp_checkout.temporary(where)
            print(f"base_in_checkout={where} -- {'a temporary worktree, removed after' if temporary else 'the worktree holding ' + branch}")
            code, info = base_in(where, target["repo"], target["label"], branch, base, declared, fetch=not args.no_fetch,
                                 leave_conflicts=not temporary)
            checks = _base_in_checks(where, target, branch, temporary) if info["result"] == "merged" else 0
        if code and temporary:
            print(f"base_in_checkout={where} was removed: to resolve it by hand, git -C {shlex.quote(str(path))} worktree add "
                  f"<a folder> {shlex.quote(branch)}, then the merge there")
    for pair in (declared or wf_release.detect(path, branch)) if code == 0 else []:
        size = len(wf_release.blob(path, branch, pair["changelog"]) or b"")
        if size > wf_release.WARN_LINE and wf_release.archive_top(path, branch, pair):
            print(f"warning: {pair['changelog']} is {size} B, above the {wf_release.WARN_LINE} B near line: the "
                  f"landing moves its oldest releases to the next changelog/NN.md beside it; a branch never does")
    if working is not None and code == 0:
        flag = f" --repo {target['repo']}" if target["repo"] else ""
        if branch == current:
            print(f"next: {WORKFLOW_CMD} pr carve {args.phase}{flag} rebuilds the carved branches on it (the carve runs before the branches open)")
        else:
            print(f"next: pr carve reads the branch checked out in {path} ({current or 'a detached HEAD'}): check out {branch} "
                  f"there, then {WORKFLOW_CMD} pr carve {args.phase}{flag} rebuilds the carved branches on it")
    return code or checks


TAIL_LINES = 30


def _base_in_checks(where, target: dict, branch: str, temporary: bool) -> int:
    """P155: after a real merge (`result=merged`; never up-to-date, fast-forward or renumbered, and never the landing's
    settle, which calls `base_in` itself), the repo's recorded fast check (`repo check`) runs by the shell in the merged
    checkout `where`, so a merge that broke the tree is seen at the merge: `checks=pass`, or `checks=failed` with its exit
    and its output's tail (exit 1; the merge stays committed). None recorded: one `checks=due` line naming the repo's
    rules files. A temporary worktree has no installed dependencies (.venv, node_modules): the line says where it ran."""
    command = wf_fast_check.fast_check(target["repo"])
    flag = f" --repo {target['repo']}" if target["repo"] else ""
    if command is None:
        rules = wf_fast_check.repo_rules_files(target["repo"])
        print(f"checks=due -- no fast check recorded for {target['label']}: run the one its rules files state "
              f"({', '.join(rules) or 'none found'}) on {branch} before the review; the operator's word records it: "
              f"{WORKFLOW_CMD} repo check --fast \"<command>\"{flag}")
        return 0
    there = f"{where} ({'a temporary worktree, removed after' if temporary else 'the checkout holding ' + branch})"
    sys.stdout.flush()
    try:
        done = subprocess.run(command, shell=True, cwd=str(where), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace")
    except OSError as exc:
        print(f"checks=failed command={command} exit=none -- it did not start in {there}: {exc}")
        return 1
    if done.returncode == 0:
        print(f"checks=pass command={command} -- ran in {there}")
        return 0
    lines = done.stdout.rstrip("\n").splitlines()
    print(f"checks=failed command={command} exit={done.returncode} -- ran in {there}; the merge stays committed: fix "
          f"the merged tree on {branch}" + (f"; its output's last {TAIL_LINES} of {len(lines)} lines:" if len(lines) > TAIL_LINES
                                             else "; its output:" if lines else "; no output"))
    for line in lines[-TAIL_LINES:]:
        print(f"  {line}")
    return 1


def _pre_pr_working(args: argparse.Namespace, target: dict, path, mine: list, current):
    """The carve runs before the branches open. While the repo has carved branches and none has a PR (`url`; no
    remote state is read), the base goes to the branch the carve reads -- `--branch` when it is the one checked out
    there or holds the head last carved, else the one checked out when it holds that head -- and the next `pr carve`
    rebuilds the carved branches on it: returns that branch as an entry `{branch, base}` (the base its bottom carved
    branches record). Any other branch is refused, nothing merged. None otherwise: no carved branch, one has a PR (they
    are ordinary PR branches then), or `--branch` names another recorded branch."""
    carved = [e for e in mine if isinstance(e.get("carved_from"), dict)]
    if not carved or any(e.get("url") for e in carved):
        return None
    names = {e["branch"] for e in carved}
    if args.branch and args.branch not in names and any(e.get("branch") == args.branch for e in mine):
        return None
    head = carved[0]["carved_from"]["work"]
    base = next((e["base"] for e in carved if e.get("base") not in names), carved[0]["base"])
    flag = f" --repo {target['repo']}" if target["repo"] else ""
    local = lambda b: bool(b) and b not in names and b != base and bool(_rev_parse(f"refs/heads/{b}", cwd=path))  # noqa: E731
    holds = lambda b: local(b) and _is_ancestor(path, head, f"refs/heads/{b}")  # noqa: E731
    wanted = args.branch or current
    # the branch the carve reads: the one checked out here (a rewritten working branch too), or one holding the head last carved
    if not (holds(wanted) or (args.branch and wanted == current and local(wanted))):
        work = current if local(current) and holds(current) else "<the working branch>"
        why = (f"{wanted} is a branch pr carve wrote" if wanted in names else f"{wanted} is the base" if wanted == base
               else f"{wanted} is not a local branch" if args.branch and not local(wanted)
               else f"{wanted} is neither checked out in {path} (where pr carve reads) nor holds {head[:7]}, the head last carved"
               if args.branch else f"{wanted or 'the detached HEAD'} does not hold {head[:7]}, the head last carved")
        raise SystemExit(f"pr base-in {args.phase}: {why}, and no carved branch of {target['label']} has a PR yet: the carve runs "
                         f"before the branches open, so the base goes to the working branch -- {WORKFLOW_CMD} pr base-in {args.phase}{flag} "
                         f"--branch {work}, then {WORKFLOW_CMD} pr carve {args.phase}{flag} rebuilds them on it -- nothing was changed")
    return {"branch": wanted, "base": base}


def _plans(path, pairs: list, mb: str, head: str, theirs: str):
    """`(plans, None)` for every release the branch moved, or `(None, ReleaseConflict)` when one's number is not read."""
    try:
        return [p for p in (wf_release.plan(path, pair, mb, head, theirs) for pair in pairs) if p], None
    except wf_release.ReleaseConflict as exc:
        return None, exc


def _release_notes(plans: list) -> list:
    out = []
    for p in plans:
        moved = f"{p['old']}->{p['new']}" if p["new"] != p["old"] else f"{p['old']} (kept)"
        out.append(f"release={p['folder']} version_file={p['version_file']}"
                   + (f" base_version={p['base']}" if p["settle"] else "") + f" version={moved}")
    return out


def _base_in_renumber(path: Path, repo, branch: str, ref: str, head: str, theirs: str, pairs: list) -> tuple:
    """The branch already holds its base: a release it moved whose number the rule changes (a reserved gap, 0.49.0) is
    renumbered in one commit of its two files, `chore(release): <new>`; nothing else is written. A release the rule
    cannot number (wf_release.unnumbered) is kept, as before 0.51.0."""
    plans, bad = _plans(path, pairs, theirs, head, theirs)
    if bad is not None:
        print(f"conflict={bad.file}")
        print(f"result=refused -- {bad.why}; nothing was changed")
        return 1, {"result": "refused", "plans": [], "theirs": theirs}
    renamed = [p for p in plans if p["new"] != p["old"] and not p.get("hand")]
    if not renamed:
        print(f"result=up-to-date -- {branch} already holds {ref}")
        return 0, {"result": "up-to-date", "plans": plans, "theirs": theirs}
    if len(renamed) > 1:
        print(f"result=refused -- {len(renamed)} release folders to renumber ({', '.join(p['folder'] for p in renamed)}); "
              f"pr base-in settles one; nothing was changed")
        return 1, {"result": "refused", "plans": plans, "theirs": theirs}
    engine_mutation()
    try:
        files = {rel: text.encode("utf-8") for rel, text in wf_release.resolve(path, renamed[0], theirs, head, theirs).items()}
    except wf_release.ReleaseConflict as exc:
        print(f"conflict={exc.file}")
        print(f"result=refused -- {exc.why}; nothing was changed")
        return 1, {"result": "refused", "plans": plans, "theirs": theirs}
    for rel, data in files.items():
        (path / rel).write_bytes(data)
    _git(["add", "--", *files], cwd=path)
    done = _git(["commit", "-q", "-m", f"chore(release): {renamed[0]['new']}", "--", *files], cwd=path, check=False)
    if done.returncode != 0:
        _git(["checkout", "HEAD", "--", *files], cwd=path, check=False)
        print(f"result=refused -- git commit failed: {(done.stderr or done.stdout).strip()}; the release files were put back")
        return 1, {"result": "refused", "plans": plans, "theirs": theirs}
    for line in _release_notes(plans):
        print(line)
    print(f"result=renumbered head={_rev_parse('HEAD', cwd=path)[:7]} -- {branch} already held {ref}; its release "
          f"numbered above it; never pushed")
    return 0, {"result": "renumbered", "plans": plans, "theirs": theirs}


def base_in(path: Path, repo, label: str, branch: str, base: str, declared: list, fetch: bool = True,
            tip: str | None = None, leave_conflicts: bool = False) -> tuple:
    """`(exit code, info)` of taking `base` into `branch`, checked out in `path` (the caller checked that): the fetch,
    the merge and the release settle `cmd_pr_base_in` describes. `info`: `result` (merged, up-to-date, renumbered,
    fast-forward, conflicts, aborted or refused), `plans` (the releases the branch moved, as settled) and `theirs` (the
    base's sha taken in). `tip` (the landing's: the base's sha it confirmed) is what is taken in, by sha, whatever the
    base's ref reads by then; `pr base-in` passes none and takes the ref. `leave_conflicts`: when true and one release
    folder settles cleanly beside other conflicting files, stage the settled release pair and leave the merge in progress
    (`result=conflicts`, exit 1); when false (temporary worktrees, `wf_land._settle`), print the numbering and abort
    clean. Prints its lines; raises SystemExit before anything is changed."""
    if _git_operation_in_progress(cwd=path):
        raise SystemExit(f"pr base-in: {path} is mid-{_git_operation_in_progress(cwd=path)}; finish it first -- nothing was changed")
    dirty = _pr_tracked_changes(path, repo)
    if dirty:
        shown_files = ", ".join(dirty[:5]) + (f" (+{len(dirty) - 5} more)" if len(dirty) > 5 else "")
        raise SystemExit(f"pr base-in: {path} has uncommitted tracked changes a merge would mix in: {shown_files}; "
                         f"commit or stash them first -- nothing was changed")
    if fetch and "origin" in _pr_remotes(path):
        got = _git(["fetch", "origin", base], cwd=path, check=False)
        if got.returncode != 0:
            raise SystemExit(f"pr base-in: git fetch origin {base} failed: {(got.stderr or got.stdout).strip()} -- nothing was "
                             f"changed (offline: --no-fetch merges the base as last fetched)")
    full, ref = _pr_diff_ref(path, base)
    if full is None:
        raise SystemExit(f"pr base-in: base {base} is neither origin/{base} nor a local branch in {path} -- nothing was changed")
    head, theirs = _rev_parse("HEAD", cwd=path), tip or _rev_parse(full, cwd=path)
    # by sha with the message the ref's merge gets: a ref moved since the landing's read is never taken in
    what = [theirs, "-m", f"Merge {'remote-tracking ' if full.startswith('refs/remotes/') else ''}branch '{ref}' into "
                          f"{branch}"] if tip else [ref]
    print(f"base_in={label}:{branch} base={ref}" + (f" at {tip[:7]}" if tip else ""))
    pairs, missed = (declared, {}) if declared else wf_release.survey(path, head)
    if _is_ancestor(path, theirs, head):
        return _base_in_renumber(path, repo, branch, ref, head, theirs, pairs)
    if _is_ancestor(path, head, theirs):
        _git(["merge", "--ff-only", "-q", what[0]], cwd=path)
        print(f"result=fast-forward head={_rev_parse('HEAD', cwd=path)[:7]} -- {branch} had no commits of its own")
        return 0, {"result": "fast-forward", "plans": [], "theirs": theirs}
    mb = _git(["merge-base", head, theirs], cwd=path).stdout.strip()
    plans, bad = _plans(path, pairs, mb, head, theirs)
    if bad is not None:
        print(f"conflict={bad.file}")
        print(f"result=refused -- {bad.why}; nothing was changed")
        return 1, {"result": "refused", "plans": [], "theirs": theirs}
    code, result = _base_in_merge(path, repo, branch, ref, mb, head, theirs, plans, missed, what,
                                  leave_conflicts=leave_conflicts)
    return code, {"result": result, "plans": plans, "theirs": theirs}


def _base_in_merge(path: Path, repo, branch: str, ref: str, mb: str, head: str, theirs: str, plans: list, missed: dict,
                   what: list, leave_conflicts: bool = False) -> tuple:
    """The merge `base_in` starts (`git merge` of `what`: the ref, or base_in's tip by sha) and commits, leaves the
    settled release files staged beside non-release conflicts when `leave_conflicts` is true and one release folder
    settles (`result=conflicts`, exit 1), or aborts (exit 1) with the tree as it was."""
    engine_mutation()  # the merge, the settled release files and the commit: an older engine than the stamp writes none
    proc = _git(["merge", "--no-ff", "--no-commit", *what], cwd=path, check=False)
    if _git_operation_in_progress(cwd=path) != "merge":
        print(f"result=refused -- git merge {ref} did not start: {(proc.stderr or proc.stdout).strip()}")
        return 1, "refused"
    try:  # from here any failure aborts the merge; every check runs before the first write, so the tree stays clean
        settle = [p for p in plans if p["settle"]]
        release_files = {f for p in settle for f in (p["version_file"], p["changelog"])}
        unmerged = [f for f in _git(["diff", "--name-only", "-z", "--diff-filter=U"], cwd=path).stdout.split("\0") if f]
        other = [f for f in unmerged if f not in release_files]
        if len(settle) > 1:
            return _base_in_abort(path, repo, other, f"{len(settle)} release folders need settling "
                                  f"({', '.join(p['folder'] for p in settle)}); pr base-in settles one", ref)
        if other and not settle:
            why = f"{len(other)} file(s) conflict outside the release files it settles"
            unsettled = wf_release.missed_lines(missed, other)
            if unsettled:
                why += (f" ({'; '.join(unsettled)}; name a pair with --release <version file>:<changelog>, and only "
                        f"UTF-8 release files with LF endings settle)")
            return _base_in_abort(path, repo, other, why, ref)
        files = {rel: text.encode("utf-8") for p in settle for rel, text in wf_release.resolve(path, p, mb, head, theirs).items()}
        notes = _release_notes(plans)
        if other:
            unsettled = wf_release.missed_lines(missed, other)
            missed_note = (f" ({'; '.join(unsettled)}; name a pair with --release <version file>:<changelog>, and only "
                           f"UTF-8 release files with LF endings settle)" if unsettled else "")
            if not leave_conflicts:
                for line in notes:
                    print(line)
                why = f"{len(other)} file(s) conflict outside the release files it settles" + missed_note
                return _base_in_abort(path, repo, other, why, ref)
            for rel, data in files.items():  # the first write: one folder's two files, staged; leave only `other` unmerged
                (path / rel).write_bytes(data)
            if files:
                _git(["add", "--", *files], cwd=path)
            left = [f for f in _git(["diff", "--name-only", "-z", "--diff-filter=U"], cwd=path).stdout.split("\0") if f]
            if not left or set(left) != set(other):
                return _base_in_abort(path, repo, left or other, "conflicts changed unexpectedly after the release files settled", ref)
            for line in notes:
                print(line)
            for f in left:
                print(f"conflict={f}")
            print(f"result=conflicts -- settled the release files; {len(left)} other file(s) conflict{missed_note} "
                  f"(merge left in progress): resolve each, git add, then git commit --no-edit --cleanup=strip "
                  f"(or git merge --abort to drop it)")
            return 1, "conflicts"
        for rel, data in files.items():  # the first write: one folder's two files
            (path / rel).write_bytes(data)
        if files:
            _git(["add", "--", *files], cwd=path)
        left = [f for f in _git(["diff", "--name-only", "-z", "--diff-filter=U"], cwd=path).stdout.split("\0") if f]
        if left:
            return _base_in_abort(path, repo, left, "conflicts left after the release files settled", ref)
        # git's merge line alone: --cleanup=strip drops the `# Conflicts:` comment lines --no-edit would keep
        done = _git(["commit", "--no-edit", "--cleanup=strip", "-q"], cwd=path, check=False)
    except wf_release.ReleaseConflict as exc:
        return _base_in_abort(path, repo, [exc.file], exc.why, ref)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - an engine fault mid-merge still leaves the repo as it was
        return _base_in_abort(path, repo, [], f"an error mid-merge: {type(exc).__name__}: {exc}", ref)
    if done.returncode != 0:
        return _base_in_abort(path, repo, [], f"git commit failed: {(done.stderr or done.stdout).strip()}", ref)
    for line in notes:
        print(line)
    print(f"result=merged head={_rev_parse('HEAD', cwd=path)[:7]} -- {ref} merged into {branch}; never pushed")
    return 0, "merged"


def cmd_pr_record(args: argparse.Namespace) -> None:
    """Record the PR opened on the operator's word (`--url`, on the matching branch entry; a phase from before previews
    recorded the draft its pass opened), or waive the phase's PR (`--waive --note`): a phase with no product change
    worth a PR."""
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    if args.waive:
        if args.url or args.branch or args.repo:
            raise SystemExit("pr record --waive takes only --note: it waives the phase's PR as a whole -- nothing was written")
        if not (args.note or "").strip():
            raise SystemExit(f"pr record {args.phase} --waive requires --note \"why this phase needs no PR\" -- nothing was written")
        block = _ensure_pr(data)
        block["waived"] = {"note": args.note.strip(), "at": now_iso()}
        write_json(pdir / "phase.json", data)
        append_event("pr_waived", phase=args.phase)
        rebuild_index_and_state()
        print(f"pr_waived={_one_line(args.note)}")
        print(f"pr record: phase {args.phase}'s PR waived -- review --verdict pass no longer waits on a preview or a PR")
        return
    if args.note:
        raise SystemExit("pr record --note belongs to --waive -- nothing was written")
    if not _pr_url_ok(args.url):
        raise SystemExit(f"pr record needs --url <the PR's http(s) URL> (or --waive --note \"why\"); got {args.url!r} -- nothing was written")
    repos = nested_repos()
    if args.repo and not repos:
        raise SystemExit("pr record --repo: refused -- a multi-repo host only; a single-repo host or a root install has one repo: drop --repo")
    if "pr" in data and phase_pr(data) is None:
        _ensure_pr(data)  # raises on a malformed block
    block = phase_pr(data)
    entries = block["branches"] if block else []
    hits = [e for e in entries if (args.repo is None or e.get("repo") == args.repo) and (args.branch is None or e.get("branch") == args.branch)]
    recorded = ", ".join(_pr_label(e) for e in entries) or "none"
    if not hits:
        asked = f"{args.repo or _pr_one_repo()}:{args.branch}" if args.branch else (args.repo or "this phase")
        raise SystemExit(f"pr record: no recorded PR branch matches {asked} (recorded: {recorded}); record it first: "
                         f"{WORKFLOW_CMD} pr branch {args.phase}{' --repo <name>' if repos else ''} --name <branch> -- nothing was written")
    if len(hits) > 1:
        raise SystemExit(f"pr record: {len(hits)} recorded branches match ({', '.join(_pr_label(e) for e in hits)}); name one with "
                         f"{'--repo and ' if repos else ''}--branch -- nothing was written")
    entry = hits[0]
    url = args.url.strip()
    unpassed = (data.get("review") or {}).get("status") != "pass"
    if unpassed:
        # A PR recorded before the pass (mid-phase, or one opened on a required gate's cleared word) needs a
        # fresh-eyes read of the tip with every finding ruled: R0's head check (a read or a review record) and R1.
        refusals = pass_record_refusals(args.phase, data, "pr")
        if refusals:
            raise SystemExit(f"pr record {args.phase} --url: refused -- {_pr_label(entry)} is recorded before {args.phase}'s review "
                             f"passed, and no read of its tip holds ({wf_record.RECORD_REL}): run read-code on the branch, fix "
                             f"what it upholds, then record it:\n" + "\n".join(f"  {r}" for r in refusals) + "\nnothing was written")
    # The PR's state (v102), the one read close compares the PR against; re-run on the same URL after a fix round's
    # push re-records it. gh missing or failing records the URL alone, with advice. A plain PR is open before a
    # gated phase's pass (it opens on the cleared word), so no warning; the state gh read is recorded too, so the
    # phase page reads a plain PR as open (ready) and a draft as a draft.
    out, why = _gh(["pr", "view", url, "--json", PR_DRAFT_FIELDS + ",isDraft,state"], cwd=_pr_entry_path(entry, data))
    view = _json_or_none(out) if why is None else None
    if entry.get("url") != url or not entry.get("opened_at"):
        entry["opened_at"] = now_iso()
    if entry.get("url") != url:  # P52: a new PR -- the old one's synced lifecycle no longer describes it
        for key in PR_BRANCH_OPTIONAL_KEYS:
            entry.pop(key, None)
    entry["url"] = url
    if isinstance(view, dict) and view.get("headRefOid"):
        entry.update(_pr_draft_state(view))
        if _pr_gh_state(view):
            _pr_apply_view(entry, view, now_iso())
    else:
        for key in PR_DRAFT_KEYS:
            entry.pop(key, None)
    write_json(pdir / "phase.json", data)
    append_event("pr_recorded", phase=args.phase, repo=entry.get("repo"), branch=entry.get("branch"), url=url)
    rebuild_index_and_state()
    print(f"pr_branch={_pr_label(entry)} base={_pr_shown_base(entry, data)} url={url}")
    if entry.get("head"):
        print(f"pr_draft_state={_pr_label(entry)} head={entry['head'][:7]} updated_at={entry.get('updated_at') or 'none'} comments={entry.get('comments')}")
    else:
        print(f"advice: the PR's state was not read ({why or 'gh answered no PR head'}); close {args.phase} asks for a read by hand "
              f"until it is: re-run this once gh answers")
    left = [e for e in entries if not e.get("url")]
    if left:
        print(f"pr record: {len(left)} recorded branch(es) still have no PR: {', '.join(_pr_label(e) for e in left)}")


def _phase_scope_product_files(phase_id: str):
    """The product files `phase scope <P>` lists in the phase's committed range (its JSON `files`, the
    union over repos on a multi-repo host), or None when it cannot answer. Uncommitted files do not
    count: a phase's product lands in commits before its pass, and an operator's stray working-tree
    file must never hold a review."""
    import contextlib
    import io
    ns = argparse.Namespace(phase=phase_id, base=None, head=None, json=True, repo=None, pathspec=False)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            phase_scope(ns)
        out = json.loads(buf.getvalue())
    except (SystemExit, Exception):  # noqa: BLE001 - an unreadable scope is reported by the caller, never fatal here
        return None
    files = out.get("files") if isinstance(out, dict) else None
    return [f.get("path") for f in files if isinstance(f, dict)] if isinstance(files, list) else None


# ---------------------------------------------------------------------------
# P125: the pass record (`topics/review-record.json`, validated by wf_record). A phase `phase new` stamped
# `pass_record` with product files in `phase scope` passes (`review --verdict pass`, so the close's pass step),
# opens its gate and records a PR before its pass only on a record that holds; a legacy phase passes as before,
# with one line; a phase with no product file is exempt.

PASS_RECORD_LEGACY = "pass_record: legacy phase -- pass recorded without the record"


def _pass_record_ranges(phase_id: str, data: dict):
    """(ranges, None) for the repos `phase scope <P>` lists committed product files in (wf_record_git.scope_ranges:
    name, cwd, base, head, files repo-relative, deleted, prefix, added), or (None, why)."""
    import contextlib
    import io
    ns = argparse.Namespace(phase=phase_id, base=None, head=None, json=True, repo=None, pathspec=False)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            phase_scope(ns)
        out = json.loads(buf.getvalue())
    except SystemExit as exc:
        return None, f"phase scope {phase_id} refused: {_one_line(str(exc.code))}"
    except Exception as exc:  # noqa: BLE001 - reported by the caller as a refusal, never a crash
        return None, f"phase scope {phase_id} could not be read: {_one_line(str(exc))}"

    def entry(name, cwd, block, prefix):
        files = [f for f in (block.get("files") or []) if isinstance(f, dict) and f.get("path")]
        if prefix:
            files = [dict(f, path=f["path"][len(prefix):]) for f in files if f["path"].startswith(prefix)]
        return {"name": name, "cwd": cwd, "base": block.get("base"), "head": block.get("head"), "prefix": prefix,
                "files": [f["path"] for f in files], "deleted": [f["path"] for f in files if f.get("status") == "D"]}

    entries = []
    if isinstance(out.get("repos"), list):
        regs = {r["name"]: r for r in nested_repos()}
        for block in out["repos"]:
            if not (block.get("files") and block.get("base") and block.get("head")) or block.get("name") not in regs:
                continue
            path, _why = _phase_repo_store(regs[block["name"]], data)
            if path is not None:
                entries.append(entry(block["name"], path, block, block["path"].rstrip("/") + "/"))
        prefixes = tuple(r["path"].rstrip("/") + "/" for r in regs.values())
        own = [f for f in (out.get("files") or []) if isinstance(f, dict) and not str(f.get("path")).startswith(prefixes)]
        if own and out.get("base") and out.get("head"):
            entries.append(entry("host", HOST_ROOT, dict(out, files=own), ""))
    elif out.get("files") and out.get("base") and out.get("head"):
        entries.append(entry("host", HOST_ROOT if NESTED is not None else ROOT, out, ""))
    return wf_record_git.scope_ranges(entries), None


def pass_record_refusals(phase_id: str, data: dict, mode: str = "pass"):
    """None when the record does not apply (a legacy phase, or no product file in phase scope); else R0's and R1's
    refusal lines (empty: it holds). `mode` pass: a kind-review record (review --verdict pass, gate open, the close's
    pass step); `pr`: any kind (pr record before the pass)."""
    if not data.get("pass_record"):
        return None
    pdir = require_phase(phase_id)
    ranges, why = _pass_record_ranges(phase_id, data)
    if ranges is None:
        return [f"R0: {why}"]
    if not ranges:
        return None
    rec, bad = wf_record.load(pdir / wf_record.RECORD_REL)
    if bad:
        return [f"R0: {wf_record.RECORD_REL} {bad}"]
    acceptance = phase_acceptance(data)
    return wf_record.check(rec, phase=phase_id, pdir=pdir, ranges=ranges, slices=wf_record.phase_slices(pdir),
                           required_gate=bool(acceptance and acceptance.get("required") is True), any_kind=(mode == "pr"))


def pass_record_shape_problems(pdir: Path) -> list:
    """`check`'s read of a phase's record: one line per shape problem (none when it is absent)."""
    rec, bad = wf_record.load(pdir / wf_record.RECORD_REL)
    if bad:
        return [bad]
    return wf_record.shape_problems(rec) if rec is not None else []


def require_pass_record(phase_id: str, data: dict, what: str, legacy_line: bool = False) -> None:
    """Refuse `what` (nothing written yet) unless the pass record holds: one line per broken rule. `legacy_line`:
    a legacy phase prints its one line (the pass)."""
    if legacy_line and not data.get("pass_record"):
        print(PASS_RECORD_LEGACY)
    refusals = pass_record_refusals(phase_id, data, "pass")
    if refusals:
        raise SystemExit(f"{what}: refused -- the pass record ({wf_record.RECORD_REL}) does not hold:\n"
                         + "\n".join(f"  {r}" for r in refusals) + "\nnothing was written")


def _pr_preview_advice(phase_id: str, data: dict) -> None:
    """At a pass, advice (v102: never a refusal) when a branch is not previewed: a recorded branch has no URL
    and no preview, or the block records no branch while `phase scope` lists product files; silent when waived or with
    no block. Nothing is pushed or opened at a pass: each branch opens on the operator's word, at close's reread."""
    block = phase_pr(data) if "pr" in data else None
    if block is None:
        if "pr" in data:
            print(f"pr: phase {phase_id} has a malformed pr block -- treated as absent (run: {WORKFLOW_CMD} check --no-rebuild)")
        return
    if isinstance(block.get("waived"), dict):
        print(f"pr: waived ({_one_line(block['waived'].get('note') or '')}) -- pass recorded without a PR")
        return
    repo_flag = " --repo <name>" if nested_repos() else ""

    def how(line: str) -> str:
        return (f"preview it (pr skill: Preview the branches: {line}) and show the operator; nothing is pushed or opened "
                f"before their word (close {phase_id}: Open on the word); whether it will reach the Library, read-only: "
                f"{WORKFLOW_CMD} pr preview {phase_id} --check; or {WORKFLOW_CMD} pr record {phase_id} --waive --note \"why\"")
    for e in block["branches"]:  # each branch's own line: running it re-saves no other branch's preview
        if not e.get("url") and latest_preview(data, e) is None:
            print(f"advice: pr_preview=due -- {_pr_label(e)} (base {_pr_shown_base(e, data)}) has no preview: {how(preview_line(phase_id, e))}")
    if not block["branches"]:
        files = _phase_scope_product_files(phase_id)
        if files:
            print(f"advice: pr_preview=due -- phase {phase_id} changed {len(files)} product file(s) (phase scope {phase_id}) but records "
                  f"no PR branch: {WORKFLOW_CMD} pr branch {phase_id}{repo_flag} --name <branch>, then {how(f'{WORKFLOW_CMD} pr preview {phase_id}')}")


def _pr_preview_due(phase: dict) -> bool:
    """True while the phase is at its review: its REVIEW slice is in_progress or in_review, the phase is
    in_review, or its acceptance gate is open (`phase` may carry `slices`, as all_active_phases builds it). The
    branches are previewed when the review would pass, before the gate opens or the pass is recorded (the drafts
    opened there before previews). A REVIEW slice that is `pending` (a typed stop) is not due: its stop governs, and no
    replacement line prints (D120)."""
    if phase.get("status") == "in_review" or (phase.get("status") == "pending" and acceptance_gate_is_open(phase)):
        return True
    rid = f"{phase.get('id')}.REVIEW"
    slices = phase.get("slices")
    if isinstance(slices, list):
        review = next((s for s in slices if isinstance(s, dict) and s.get("id") == rid), None)
    else:
        sj = ACTIVE / str(phase.get("id")) / "slices" / rid / "slice.json"
        try:
            review = read_json(sj) if sj.is_file() else None
        except (OSError, ValueError):
            review = None
    return bool(review and review.get("status") in ("in_progress", "in_review"))


def pr_lines(phase: dict) -> list:
    """`next`'s PR lines for a phase with a `pr` block (silent without one): one `pr_branch=` per entry,
    `pr_waived=` when waived, and `pr_preview=due` while the phase is at its review with a branch neither opened nor
    previewed."""
    block = phase_pr(phase)
    if block is None:
        return []
    lines = [f"pr_branch={_pr_label(e)} base={_pr_shown_base(e, phase)} url={e.get('url') or 'none'}" for e in block["branches"]]
    waived = block.get("waived")
    if isinstance(waived, dict):
        lines.append(f"pr_waived={_one_line(waived.get('note') or '')}")
    elif any(not e.get("url") and latest_preview(phase, e) is None for e in block["branches"]) and _pr_preview_due(phase):
        lines.append(PR_PREVIEW_DUE)
    return lines


def _pr_next_lines(phase_id) -> list:
    if not phase_id:
        return []
    try:
        return pr_lines(read_json(ACTIVE / phase_id / "phase.json"))
    except (OSError, ValueError, SystemExit):
        return []
