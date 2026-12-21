"""`cloud_run`, the command boundary (the refresh, the hook's fail-open), the commit step, the waiting commits and
`mark-committed`, the link's refusals and its default, and the plan and write of a link that adopts phases in flight."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from urllib.parse import urlparse

import wf_section
import wf_cold
import wf_refresh
from wf_store import ENGINE, HOST_ROOT, NESTED, ROOT, ROOT_ENV, shown
from wf_model import GENERATED_FILES, nested_repos, now_iso, read_json
from wf_stamp import DEFAULT_REFRESH_ENV, engine_verdict, write_json, write_text
from wf_ids import _meter_ts, all_active_phases, append_event, phase_dirs, phase_execution, phase_in_flight
from wf_gitio import _git, _git_available, _git_dir, _worktree_entries
from wf_select import current_stream, normalize_id_args
from wf_section import rebuild_index_and_state
from wf_phases import require_slice
from wf_repo_base import _in_worktree_set, NOT_IN_SET, _phase_repo_path, PRODUCT_PATHSPEC, _status_product_files
from wf_scope import product_pathspec, REPO_PATHSPEC
from wf_design import resolve_design_slice
from wf_net import CLOUD_HOOK_BUDGET

from wf_cloud import (
    CLOUD_DIR, CLOUD_FAIL_OPEN, CLOUD_HOOK_LOCK_WAIT, cloud_kind, cloud_linked, CLOUD_LOCK_WAIT, cloud_read_link,
    _cloud_remove, cloud_scan, cloud_server_check, cloud_stop_line, cloud_truth_rel, _cloud_write_bytes, CloudError,
    CloudLock,
)
from wf_cloud_lease import cloud_lease, cloud_lease_refusal
from wf_cloud_inbox import CLOUD_INBOX_AT
from wf_cloud_session import CloudSession
from wf_cloud_checkout import cloud_my_checkout


def cloud_run(args: argparse.Namespace, tokens: list):
    """`main()`'s command call in a linked checkout, under the checkout's lock: begin, the command unchanged,
    then the commit (also after a refusal). A failed begin refuses before the command runs; a failed commit
    exits 1 even when the command succeeded, and a refusal's own line is kept. The session hook
    (CLOUD_FAIL_OPEN) never fails on the cloud: any cloud stop becomes a note and it runs on the disk, and its
    whole cloud time (the lock wait and every request) stays inside CLOUD_HOOK_BUDGET. Its rebuild after a pull never
    refreshes the default checkout (wf_section.REFRESH_DEFAULT), so nothing outside that budget waits on another
    checkout: the stream's next ordinary command refreshes it."""
    if args.cmd == "check" and os.environ.get(DEFAULT_REFRESH_ENV):
        return cloud_refresh(args)
    fail_open = args.cmd in CLOUD_FAIL_OPEN
    deadline = time.monotonic() + CLOUD_HOOK_BUDGET if fail_open else None
    lock = CloudLock(min(CLOUD_HOOK_LOCK_WAIT, CLOUD_HOOK_BUDGET) if fail_open else CLOUD_LOCK_WAIT)
    refresh = wf_section.REFRESH_DEFAULT
    wf_section.REFRESH_DEFAULT = refresh and not fail_open
    try:
        try:
            lock.acquire()
        except Exception as exc:  # noqa: BLE001 - one line, whatever stopped it
            if fail_open:
                return cloud_fail_open(args, cloud_stop_line(exc, "begin"))
            raise SystemExit(cloud_stop_line(exc, "begin"))
        try:
            return cloud_boundary(args, tokens, fail_open, deadline)
        finally:
            lock.release()
    finally:
        wf_section.REFRESH_DEFAULT = refresh


def cloud_refresh(args: argparse.Namespace):
    """A parallel stream's refresh of this default checkout (wf_section.refresh_default_checkout): `check` on the disk
    as it is, with no pull and no batch. What it changes is the generated files, which never sync (each phase.md's
    ## Slices block is rendered from this same disk, so it stays as the last pull left it); the leased phase's
    progress they show is read from its own checkout's files. It waits for this checkout's lock, so it never writes
    beside a command running here: run by the detached refresher (wf_refresh), nobody waits on it, so it waits until
    that refresher's deadline; run by hand with the env guard, briefly. A lock still held then skips it. It reads no
    file from the network (wf_cold.LENIENT: an evicted file with no cached copy reads as absent)."""
    lock = CloudLock(wf_refresh.refresh_lock_wait(CLOUD_HOOK_LOCK_WAIT))
    try:
        lock.acquire()
    except CloudError:
        return 0
    try:
        engine_verdict()
        normalize_id_args(args)
        wf_cold.LENIENT = True
        try:
            return args.func(args)
        finally:
            wf_cold.LENIENT = False
    finally:
        lock.release()


def cloud_fail_open(args: argparse.Namespace, line: str):
    """The hook's way past a cloud stop: the command runs on the disk as it is (its ids read from it), then the
    stop as a note."""
    normalize_id_args(args)
    engine_verdict()
    wf_cold.LENIENT = True  # an evicted file with no valid cached copy reads as absent: no second wait on the network
    try:
        result = args.func(args)
    finally:
        wf_cold.LENIENT = False
    print(f"note: {line}")
    return result


def cloud_boundary(args: argparse.Namespace, tokens: list, fail_open: bool = False, deadline=None):
    """The boundary itself, with the lock held. Every failure of the begin or the commit step is one line
    (cloud_stop_line): a refusal before the command, or "on disk but not in sikstack" after it. The command's typed
    ids are resolved after the begin step's pull, against the tree sikstack holds (a brief id names what another
    checkout made, and a number two phases now share is refused); an id refusal is a refusal like the
    command's own, so the commit step still runs."""
    try:
        session = CloudSession(tokens, deadline=deadline)
        session.begin(inbox=args.cmd in CLOUD_INBOX_AT)
    except Exception as exc:  # noqa: BLE001 - a CloudError's line, or any other failure named in one
        if fail_open:
            return cloud_fail_open(args, cloud_stop_line(exc, "begin"))
        raise SystemExit(cloud_stop_line(exc, "begin"))
    try:
        engine_verdict()  # after the begin step's pull, before the command: the stamp sikstack holds is judged
        normalize_id_args(args)
        resolve_design_slice(args)  # infer sole active co-work slice from pulled truth before lease check
        leased = cloud_lease_refusal(args, session)
        if leased:
            raise SystemExit(leased)
        result = args.func(args)
    except SystemExit as stop:
        if args.cmd == "design-publish" and cloud_scan(session.cache) == session.pre:
            session.clear_journal()
            raise
        line = cloud_commit_step(session)
        if line is not None:
            if fail_open:
                print(f"note: {line}")
            elif stop.code in (None, 0):
                raise SystemExit(line)
            else:
                print(line, file=sys.stderr)
        raise
    except BrokenPipeError as crash:  # stdout's reader went away (`agenda | head -1`): not a crash when nothing changed
        if cloud_scan(session.cache) == session.pre:  # a read: the commit step has nothing to send and clears the journal
            session.clear_journal() if args.cmd == "design-publish" else cloud_commit_step(session)
        else:  # a write cut short mid-print: the journal stays `running` and names it, as any crash
            session.mark_crashed(crash)
        raise
    except BaseException as crash:  # a crash, not a refusal: no commit, the journal stays `running` and names it
        session.mark_crashed(crash)
        raise
    if args.cmd == "design-publish" and cloud_scan(session.cache) == session.pre:
        session.clear_journal()
        return result
    line = cloud_commit_step(session)
    if line is not None:
        if fail_open:
            print(f"note: {line}")
            return result
        raise SystemExit(line)
    return result


def cloud_commit_step(session: CloudSession):
    """The commit step after the command: None when it landed (or had nothing to send), else its one line. A
    failure that is not a CloudError leaves the journal as it was (`running` names it to the next command, a
    `pushing` one is resent)."""
    try:
        session.commit()
    except Exception as exc:  # noqa: BLE001 - one line, never a traceback after the command ran
        if not isinstance(exc, CloudError):
            session.mark_crashed(exc)
        return cloud_stop_line(exc, "commit")
    return None


# The link, the way back, sync, and mirror. These run outside the boundary (main() calls them directly): each
# takes the checkout's lock itself, and none goes through the begin step's journal recovery, because sync is
# how an interrupted state is resolved and unlink --from-disk is the one command that runs offline. mirror reads
# sikstack's head itself and sends nothing: no pull into the source, no commit step, no eviction (wf_mirror).
CLOUD_OWN = ("link", "unlink", "sync", "sign-in", "mirror")  # sign-in: link's old name, kept for 0.13.x
CLOUD_KEY_PROMPT = "Paste a workspace key for this project (make one under Keys on the project's page): "
# Answered in cloud mode with one line each, before anything is read or written (exit 0): a worktree phase's workflow
# state lives in sikstack, never on its branch, so there is nothing to merge; teardown releases its lease. (worktree
# start, add-repo, teardown and phase reopen run in cloud mode since 0.14.0, each on a leased phase checkout.)
CLOUD_STREAM_ANSWERED = ("worktree gate", "worktree merge-finish")
# An unused install's truth set: only what a fresh install seeds (the five plain docs, the engine stamp; an older
# install's docs/index.json and v0001 versions). Joining sikstack from one replaces these.
CLOUD_SEED_RE = re.compile(r"docs/README\.md|docs/current/(?:product|architecture|operations|qa|decisions)\.md|docs/index\.json"
                           r"|docs/versions/[^/]+/v0001_bootstrap\.md|works/events\.jsonl|works/engine\.json")
CLOUD_SHOWN_ROWS = 20


def cloud_refusal(args: argparse.Namespace):
    """The one line answering a stream command that has nothing to do in a linked checkout, or None."""
    if args.cmd in CLOUD_STREAM_ANSWERED:
        return (f"{args.cmd}: nothing to merge in cloud mode -- a worktree phase's workflow state lives in sikstack, "
                "never on its branch; worktree teardown <P>, run from the default checkout, releases its lease "
                "(nothing was written)")
    return None


def cloud_feedback_line():
    """`next`'s line in a linked checkout when sikstack's head answer (this command's begin step, no request of its
    own) counted untriaged feedback in the project and its feedback sources: how many, and the command that lists
    them. None when there is none, or sikstack named no count (an older server)."""
    session = CloudSession.active
    count = getattr(session, "feedback_untriaged", None) if session is not None else None
    if not count:
        return None
    return f"feedback_untriaged={count} (sikstack agenda-feedback list, or /agenda feedback, triages them)"


def cloud_has_capability(name: str):
    """Whether the linked server's /head response advertised `name`: True when present, False when linked and /head
    omitted it (an older server), None when not linked or no active session read /head."""
    if not cloud_linked():
        return None
    session = CloudSession.active
    caps = getattr(session, "server_capabilities", None) if session is not None else None
    if caps is None:
        return None
    return name in caps


def cloud_store_line() -> str:
    """`next`'s line in a linked checkout: the skills skip the workflow repo's commit when they see it."""
    try:
        link = cloud_read_link() or {}
    except (OSError, ValueError):
        return "store=cloud link=unreadable"
    return f"store=cloud server={link.get('server')} project={link.get('project_id')}"


# The waiting-commit record of a linked checkout. In local mode a `done` slice whose slice.json the workflow repo
# has not committed is a commit that waits (the do-* skills read git); a linked checkout never commits workflow
# state (sikstack's revisions are the history), so there the record is explicit: `mark-committed <slice>` writes
# `committed_at` into slice.json (a truth file: it syncs) after the slice's product commit. `slice finish` writes it
# itself when no product file is uncommitted in the phase's repos at the finish (cloud_finish_commit_record: nothing
# is left to commit, so nothing waits); a finish with an uncommitted product change, or one whose repos cannot be
# read, waits for mark-committed as before. A slice leaving `done` loses it; a second finish keeps it (as a second
# slice finish after a commit never waits in git). Slices done before the link were committed (link refuses an
# unclean workflow repo), so only those finished at or after the link's `linked_at` can wait. Local mode never
# reads, writes or prints any of it.
COMMITTED_AT = "committed_at"


def uncommitted_product_files():
    """The uncommitted product files (`[{status, path}]`, untracked included) in this checkout's repos, read with
    the pathspecs `phase scope` reads: at root the workspace's product pathspec; nested in one repo the host's
    (the workflow folder excluded); on a multi-repo host each registered repo whole, as this checkout reads it
    (`_phase_repo_path`: a worktree set's own repo worktrees; a repo not in the set is skipped), and the host's own
    files outside every repo. The workspace's own folder never counts, nor anything git ignores or excludes (the
    workspace files the host's info/exclude hides). None when a repo the read needs is not a readable git work
    tree, or its `git status` fails (an unreadable index), the unknown answer, which the caller treats as
    uncommitted."""
    if NESTED is None:
        return _uncommitted_in(None, PRODUCT_PATHSPEC)
    repos = nested_repos()
    if not repos:
        return _uncommitted_in(HOST_ROOT, product_pathspec())
    files = []
    for repo in repos:
        path, why = _phase_repo_path(repo, {})
        if path is None:
            if str(why).startswith(NOT_IN_SET):
                continue
            return None
        found = _uncommitted_in(path, REPO_PATHSPEC)
        if found is None:
            return None
        files += [dict(f, path=f"{repo['path']}/{f['path']}") for f in found]
    if HOST_ROOT is not None and _git_available(cwd=HOST_ROOT):
        found = _uncommitted_in(HOST_ROOT, product_pathspec(repos))
        if found is None:
            return None
        files += found
    return files


def _uncommitted_in(cwd, pathspec):
    """`_status_product_files` at `cwd`, or None when `cwd` is no git work tree or its `git status` fails there (that
    read parses whatever stdout a failed status leaves, an empty one as clean)."""
    if not _git_available(cwd=cwd):
        return None
    if _git(["status", "--porcelain", "--untracked-files=all", "--", *pathspec], cwd=cwd, check=False).returncode != 0:
        return None
    return _status_product_files(cwd=cwd, pathspec=pathspec)


def cloud_finish_commit_record(slice_id: str):
    """`slice finish`'s commit record in a linked checkout: when no product file is uncommitted in the phase's repos
    (uncommitted_product_files), `committed_at` is written into the done slice's slice.json and the one line saying so
    is returned; else None and the slice waits in commits_waiting= until mark-committed. A slice already marked keeps
    its record and gets no line. Local mode: None, nothing read or written."""
    if not cloud_linked():
        return None
    sdir = require_slice(slice_id)
    data = read_json(sdir / "slice.json")
    if data.get("status") != "done" or data.get(COMMITTED_AT):
        return None
    if uncommitted_product_files() != []:
        return None
    data[COMMITTED_AT] = now_iso()
    write_json(sdir / "slice.json", data)
    append_event("slice_commit_recorded", slice=slice_id, by="slice finish")
    return (f"{slice_id}: committed_at={data[COMMITTED_AT]} -- no product file is uncommitted in the phase's repos, "
            "so nothing waits for a commit (no mark-committed needed)")


def cloud_commit_phase_ours(phase: dict, me: str, phase_checkout: bool) -> bool:
    """True when this checkout runs `phase`, so its slices' commits are this checkout's: a worktree phase's own
    checkout runs only the phase leased to it; every other checkout runs the phases no other checkout holds."""
    lease = cloud_lease(phase)
    if phase_checkout:
        return lease is not None and lease["checkout"] == me
    return lease is None or lease["checkout"] == me


def cloud_commits_waiting(phases=None) -> list:
    """The ids of the done slices without `committed_at`, finished at or after the link, in finish order, across the
    phases this checkout runs (cloud_commit_phase_ours): a leased phase's in its own checkout only, every other phase's
    in the checkouts that hold no lease, so each checkout lists, and clears, only the commits it makes."""
    try:
        linked_at = _meter_ts((cloud_read_link() or {}).get("linked_at"))
    except (OSError, ValueError, AttributeError):
        linked_at = None  # an unreadable link: every unmarked done slice is listed, the conservative answer
    me = cloud_my_checkout()
    phases = phases if phases is not None else all_active_phases()
    phase_checkout = current_stream(phases) is not None
    rows = []
    for phase in phases:
        if me is not None and not cloud_commit_phase_ours(phase, me, phase_checkout):
            continue
        for s in phase.get("slices", []):
            if not isinstance(s, dict) or s.get("status") != "done" or s.get(COMMITTED_AT):
                continue
            done = _meter_ts(s.get("completed_at"))
            if linked_at is not None and done is not None and done < linked_at:
                continue
            rows.append((done if done is not None else float("inf"), len(rows), str(s.get("id"))))
    return [sid for _done, _n, sid in sorted(rows)]


def cloud_commits_waiting_line(phases=None) -> str:
    """`next`'s line in a linked checkout: the do-* skills read it in place of git's answer."""
    waiting = cloud_commits_waiting(phases)
    return f"commits_waiting={','.join(waiting) if waiting else 'none'}"


def mark_committed(args: argparse.Namespace) -> None:
    """A linked checkout's waiting-commit record: `committed_at` on each named done slice. All or nothing."""
    if not cloud_linked():
        raise SystemExit("mark-committed is for a linked checkout: in local mode the workflow repo's commit of a slice's "
                         "slice.json is the record (nothing was written)")
    phases = all_active_phases()
    if current_stream(phases) is not None:  # a worktree phase's own checkout records only its own phase's commits
        me = cloud_my_checkout()
        ours = {str(p.get("id")) for p in phases if cloud_commit_phase_ours(p, me, True)}
        other = [sid for sid in dict.fromkeys(args.mark_slices) if sid.split(".", 1)[0] not in ours]
        if other:
            raise SystemExit(f"mark-committed refused: {other[0]} is not in the phase this checkout holds "
                             f"({', '.join(sorted(ours)) or 'none'}), so its commit is made and recorded in the checkout that "
                             "runs it (nothing was written)")
    targets, problems = [], []
    for sid in dict.fromkeys(args.mark_slices):
        sdir = require_slice(sid)
        data = read_json(sdir / "slice.json")
        if data.get("status") != "done":
            problems.append(f"{sid} is {data.get('status')}, not done")
        else:
            targets.append((sid, sdir, data))
    if problems:
        raise SystemExit(f"mark-committed: refused -- {'; '.join(problems)}: only a done slice's commit is recorded "
                         "(nothing was written)")
    marked = False
    for sid, sdir, data in targets:
        if data.get(COMMITTED_AT):
            print(f"{sid}: already marked (committed_at={data[COMMITTED_AT]})")
            continue
        data[COMMITTED_AT] = now_iso()
        write_json(sdir / "slice.json", data)
        append_event("slice_commit_recorded", slice=sid)
        print(f"{sid}: committed_at={data[COMMITTED_AT]}")
        marked = True
    if marked:
        rebuild_index_and_state()
    print(cloud_commits_waiting_line())


def cloud_commit_hint() -> str:
    rel = os.path.relpath(ROOT, HOST_ROOT) if HOST_ROOT is not None else "."
    return f"git -C {rel} add -A && git -C {rel} commit"


def cloud_exclude() -> None:
    """Hide `.hi2vi/` and the cold reads' `cache/` in the workflow repo's common info/exclude (init does too; this
    covers an install made before either). `link` calls it, and so does a process's first cache write
    (`wf_cold.keep`), so a checkout linked before the cache existed hides it before git can see it. Never
    .gitignore, which is tracked."""
    exclude = _git_dir(common=True) / "info" / "exclude"
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    have = {l.strip() for l in existing.splitlines()}
    add = [f"/{name}/" for name in (CLOUD_DIR, wf_cold.CACHE_DIR) if not {f"{name}/", f"/{name}/", name, f"/{name}"} & have]
    if not add:
        return
    write_text(exclude, existing + ("\n" if existing and not existing.endswith("\n") else "") + "".join(f"{l}\n" for l in add))


def cloud_parse_address(address: str, command: str = "link") -> tuple:
    """(server, project id) from the project's page address, `<server>/projects/<project-id>`; a
    trailing section of that page (`/workspace`, a trailing slash) is the same project."""
    from urllib.parse import unquote
    parsed = urlparse(address.strip())
    found = re.fullmatch(r"(.*?)/projects/([^/]+)(?:/.*)?", parsed.path or "")
    if parsed.username is not None or parsed.password is not None:
        raise CloudError(f"{command} takes the project's page address with no credentials in it: nothing was written")
    if not parsed.scheme or not parsed.netloc or not found or parsed.query or parsed.fragment:
        raise CloudError(f"{command} takes the project's page address, <server>/projects/<project-id> (not {address}): "
                         "nothing was written")
    return cloud_server_check(f"{parsed.scheme}://{parsed.netloc}{found.group(1)}"), unquote(found.group(2))


def _link_phases() -> list:
    """The active phase records on disk, as link reads them (an unreadable one is skipped)."""
    phases = []
    for pdir in phase_dirs():
        try:
            phases.append(read_json(pdir / "phase.json"))
        except (OSError, ValueError):
            continue
    return phases


def cloud_link_default():
    """The default checkout's workspace root when this unlinked checkout is a phase's nested worktree (then link runs
    there: cloud_link_from_default), else None."""
    if cloud_linked() or NESTED is None or not _in_worktree_set():
        return None
    root = wf_section._default_checkout_root()
    return root if root is not None and (root / ".agentic-nested.json").is_file() else None


def cloud_link_from_default(root: Path) -> int:
    """link run in a phase's worktree of an unlinked host (0.14.0): a phase checkout cannot link itself, so the same
    command runs for the default checkout (SIKSTACK_ROOT), whose link adopts the phases in flight, this one included,
    and links each worktree as its own leased checkout (cloud_adopt_join). Every refusal is the default checkout's (its
    own uncommitted changes, a phase worktree's, a path both sides changed), and the connect page's code is that
    checkout's, so a rerun from either place keeps it. One line first names the checkout it links."""
    print(f"link: this is a phase's worktree, so it links the default checkout {root.parent}, which takes this phase "
          "in flight and links this worktree as its own checkout")
    sys.stdout.flush()
    env = {**os.environ, ROOT_ENV: str(root)}
    return subprocess.run([sys.executable, str(ENGINE), *sys.argv[1:]], env=env).returncode


def cloud_link_refusal():
    """The one line refusing a link before anything is read or written, or None: at root, in a phase's
    worktree, with a dirty workflow repo (its last commit is the known point before the link; the generated files never
    count), with a worktree of the
    workflow repo that is no phase's in flight, with a phase in flight that cannot be adopted (cloud_adopt_plan), or
    already linked. A phase in flight in its own nested worktree is adopted (0.14.0): see cloud_adopt_plan."""
    if cloud_linked():
        return f"this checkout is already linked ({cloud_store_line()}): run unlink first (nothing was written)"
    if NESTED is None:
        return ("link refuses an at-root install: cloud mode needs the nested layout, whose phase scope reads the "
                "anchors in phase.json, never the workflow repo's history (nothing was written)")
    phases = _link_phases()
    if _in_worktree_set() or current_stream(phases):
        return "link refuses in a phase's worktree: link the default checkout, where every phase then runs (nothing was written)"
    top = _git(["rev-parse", "--show-toplevel"], check=False) if _git_available() else None
    if top is None or top.returncode != 0 or os.path.realpath(top.stdout.strip()) != os.path.realpath(str(ROOT)):
        return (f"link needs {shown(ROOT)} to be a git repo of its own with a commit to come back to "
                "(nothing was written)")
    if _git(["rev-parse", "--verify", "-q", "HEAD"], check=False).returncode != 0:
        return f"link needs a first commit in {shown(ROOT)}: commit it, then link (nothing was written)"
    # The generated files never count: they are no truth (the sync never sends them) and the engine rewrites them, a
    # parallel stream's commands among them (refresh_default_checkout leaves them uncommitted here by design).
    dirty = [l[3:] for l in _git(["status", "--porcelain", "--untracked-files=all"]).stdout.splitlines()
             if l.strip() and l[3:] not in GENERATED_FILES]
    if dirty:
        return (f"link refuses a workflow repo with uncommitted changes ({len(dirty)} path(s), first {dirty[0]}): "
                f"commit them first, so its last commit is the point before the link (nothing was written)")
    return cloud_adopt_plan(phases)[1]


# Link with phases in flight (0.14.0). A worktree phase of an unlinked multi-repo host runs on its own branch of the
# workflow repo, in its nested worktree. Uploading to an empty project, link ADOPTS each one: what the phase changed
# on its branch since the merge-base with the default checkout's HEAD goes up with the default checkout's truth set,
# then the phase is leased to its worktree, which joins as its own linked checkout (cloud_phase_checkout_join). What a
# branch carries: every truth path it changed (git diff --no-renames merge-base..branch; the generated files are never
# truth), and its event log's lines past the merge-base, appended after the default checkout's. The overlay is written
# into the default checkout's own files before the first sync's scan, so its truth set equals what was sent and its
# base is honest; the branch itself is left as it is (a linked phase checkout's tracked files never count as truth)
# and teardown deletes it later. A path both sides changed (but the event log) or two phases changed, a phase
# worktree with uncommitted changes, a phase in flight with no worktree of its own here, and a worktree that is no
# phase's refuse the link in one line with nothing written.
CLOUD_ADOPT_SHOWN = 5  # paths named in an adopt refusal's one line


def _git_show(spec: str):
    """`git show <rev>:<path>` in the workflow repo: the file's bytes at that commit, or None when it has none."""
    try:
        proc = subprocess.run(["git", "show", spec], cwd=str(ROOT), capture_output=True)
    except OSError:
        return None
    return proc.stdout if proc.returncode == 0 else None


def _git_out(args: list) -> str:
    """A read-only git command's stripped stdout in the workflow repo, or "" when it fails."""
    proc = _git(args, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _git_changed(base: str, tip: str) -> dict:
    """{rel: status letter} of the truth paths `tip` changed since `base` (renames as a delete and an add)."""
    proc = _git(["diff", "--no-renames", "--name-status", "-z", base, tip, "--", "works", "docs"], check=False)
    bits, found = (proc.stdout if proc.returncode == 0 else "").split("\0"), {}
    for i in range(0, len(bits) - 1, 2):
        if cloud_truth_rel(bits[i + 1]):
            found[bits[i + 1]] = bits[i][:1]
    return found


def _adopt_listed(paths: list) -> str:
    more = f" and {len(paths) - CLOUD_ADOPT_SHOWN} more" if len(paths) > CLOUD_ADOPT_SHOWN else ""
    return ", ".join(paths[:CLOUD_ADOPT_SHOWN]) + more


def _adopt_new_lines(older: bytes, newer: bytes) -> bytes:
    """The event log's complete lines in `newer` past `older` (its merge-base copy): the tail when `newer` extends it,
    else every line `older` does not hold (counted, as a union merge keeps them)."""
    cut = newer.rfind(b"\n") + 1
    newer = newer[:cut]
    if newer.startswith(older):
        return newer[len(older):]
    held = {}
    for line in older.split(b"\n")[:-1] if older.endswith(b"\n") else older.split(b"\n"):
        held[line] = held.get(line, 0) + 1
    keep = []
    for line in newer.split(b"\n")[:-1]:
        if held.get(line, 0):
            held[line] -= 1
        else:
            keep.append(line + b"\n")
    return b"".join(keep)


def cloud_adopt_plan(phases=None) -> tuple:
    """(the phases in flight link adopts, the one line refusing the link or None). Each adopted phase is {id, branch,
    worktree, host_worktree, files: {rel: the branch's bytes, or None for a deletion}, events: the branch's event lines
    past the merge-base}. Read-only: git reads in the workflow repo and the phase worktrees, nothing written."""
    phases = _link_phases() if phases is None else phases
    worktrees = {os.path.realpath(path): (path, ref) for path, ref in _worktree_entries()[1:]}
    adopt, problems, stamped = [], [], set()
    for data in phases:
        if not phase_in_flight(data):
            continue
        pid, execution = str(data.get("id")), phase_execution(data) or {}
        branch, wt = execution.get("branch"), execution.get("worktree")
        held = worktrees.get(os.path.realpath(str(wt))) if isinstance(wt, str) and wt else None
        if held is None:
            problems.append(f"phase {pid} is in flight on its own stream ({branch}) with no worktree of its own here "
                            f"({wt or 'none stamped'}), so there is nothing to adopt: merge it and tear it down first "
                            f"(worktree teardown {pid})")
            continue
        stamped.add(os.path.realpath(str(wt)))
        if held[1] != f"refs/heads/{branch}":
            problems.append(f"phase {pid}'s worktree {held[0]} is on {held[1] or 'a detached HEAD'}, not its branch "
                            f"{branch}: switch it back first")
            continue
        status = _git(["status", "--porcelain", "--untracked-files=all"], cwd=held[0], check=False)
        dirty = [l[3:] for l in (status.stdout or "").splitlines() if l.strip()] if status.returncode == 0 else ["(git status failed)"]
        if dirty:
            problems.append(f"phase {pid}'s worktree {held[0]} holds uncommitted changes ({len(dirty)} path(s): "
                            f"{_adopt_listed(dirty)}): commit them on {branch} there first")
            continue
        base = _git_out(["merge-base", "HEAD", f"refs/heads/{branch}"])
        if not base:
            problems.append(f"phase {pid}'s branch {branch} shares no history with this checkout's HEAD")
            continue
        adopt.append({"id": pid, "branch": branch, "worktree": held[0], "host_worktree": execution.get("host_worktree"),
                      "base": base, "files": {}, "events": b""})
    others = [path for real, (path, _ref) in worktrees.items() if real not in stamped]
    if others:
        return [], (f"link refuses while the workflow repo has another worktree ({others[0]}), which is no phase's "
                    "in flight: tear it down first (nothing was written)")
    claimed = {}  # rel -> (phase id, blob)
    for item in adopt if not problems else ():
        ref = f"refs/heads/{item['branch']}"
        mine, theirs = _git_changed(item["base"], ref), _git_changed(item["base"], "HEAD")
        both, shared = [], []
        for rel, letter in sorted(mine.items()):
            if cloud_kind(rel) == "append":
                older = _git_show(f"{item['base']}:{rel}") or b""
                item["events"] += _adopt_new_lines(older, _git_show(f"{ref}:{rel}") or b"")
                continue
            blob = None if letter == "D" else _git_out(["rev-parse", f"{ref}:{rel}"])
            if rel in theirs and blob != (None if theirs[rel] == "D" else _git_out(["rev-parse", f"HEAD:{rel}"])):
                both.append(rel)
            elif rel in claimed and claimed[rel][1] != blob:
                shared.append(f"{rel} (also {claimed[rel][0]})")
            else:
                claimed[rel] = (item["id"], blob)
                item["files"][rel] = None if letter == "D" else _git_show(f"{ref}:{rel}")
                if item["files"][rel] is None and letter != "D":
                    problems.append(f"phase {item['id']}'s {rel} could not be read from {item['branch']}")
        if both:
            problems.append(f"{len(both)} path(s) changed both on phase {item['id']}'s branch {item['branch']} and here "
                            f"since their merge-base ({_adopt_listed(both)}): keep one side's copy on both, commit it, "
                            "then link")
        if shared:
            problems.append(f"{len(shared)} path(s) changed by two phases in flight ({_adopt_listed(shared)}): keep one "
                            "phase's copy, commit it, then link")
    if problems:
        return [], ("link refuses to adopt the phases in flight: " + "; ".join(problems) + " (nothing was written)")
    return adopt, None


def cloud_adopt_write(adopt: list, parent: str) -> None:
    """The adopt's overlay, into the default checkout's own files before the first sync's scan: each phase's branch
    copies (a deletion removed), its event lines appended, then its lease (`<parent>.<phase id>`, the shape worktree
    start writes) in its phase.json; the generated files rebuilt. A write error puts back what it wrote, from HEAD."""
    written = []
    try:
        for item in adopt:
            for rel, data in sorted(item["files"].items()):
                written.append(rel)
                if data is None:
                    _cloud_remove(rel)
                else:
                    _cloud_write_bytes(ROOT / rel, data)
            if item["events"]:
                rel = "works/events.jsonl"
                written.append(rel)
                path = ROOT / rel
                old = path.read_bytes() if path.is_file() else b""
                _cloud_write_bytes(path, old + (b"\n" if old and not old.endswith(b"\n") else b"") + item["events"])
            for pdir in phase_dirs():
                data = read_json(pdir / "phase.json")
                if str(data.get("id")) == item["id"] and isinstance(data.get("execution"), dict):
                    written.append((pdir / "phase.json").relative_to(ROOT).as_posix())
                    data["execution"]["lease"] = {"checkout": f"{parent}.{item['id']}", "at": now_iso()}
                    write_json(pdir / "phase.json", data)
                    break
            else:
                raise OSError(f"phase {item['id']}'s phase.json with its execution block is not on disk after the overlay")
        rebuild_index_and_state()
    except Exception:
        for rel in dict.fromkeys(written):
            if _git(["cat-file", "-e", f"HEAD:{rel}"], check=False).returncode == 0:
                _git(["checkout", "-q", "HEAD", "--", rel], check=False)
            else:
                _cloud_remove(rel)
        try:
            rebuild_index_and_state()
        except Exception:  # noqa: BLE001 - the write error is the line to show
            pass
        raise
