"""`phase archive <P>` on a phase with its own worktree set (P130-3g): the retire, and the hand-off that runs it in the
main host checkout when it is typed inside the set.

The retire is the teardown's own guards and steps (wf_teardown._parallel_teardown_nested with `retire=`), with three
differences: the ignored, worktree-only files the teardown would not discard (wf_discard) are moved to one folder,
<main host checkout>/.claude/retired/<P>-<slug>/ (each at its path in the set; the host's exclude hides it), instead of
refusing or being deleted; in local mode an unmerged phase branch is kept, not refused; and the record archived is the
phase branch's copy of the phase folder when only that branch has commits on it the other side lacks (the slices
advanced there), else this checkout's, and when both sides have such commits the retire is refused with nothing
removed -- one archive, never two, never one that drops the other side's commits. In a linked checkout the record is sikstack's copy (on this disk after the begin
step), the phase branch is deleted as the teardown deletes it, and the lease leaves with the archive's move in this
command's one batch: the boundary lets only the holder's parent run it (wf_cloud_lease.CLOUD_LEASE_PARENT)."""
from __future__ import annotations

import copy
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from wf_store import ENGINE, HOST_ROOT, NESTED, ROOT, ROOT_ENV, shown, WORKFLOW_CMD
from wf_model import MAIN_HOST, read_json, slugify
from wf_stamp import engine_mutation, write_json
from wf_ids import append_event, phase_execution
from wf_gitio import _branch_exists, _git, _git_dir, _repo_prefix
from wf_select import normalize_id_args
from wf_section import rebuild_index_and_state
from wf_phases import require_phase
from wf_card import _archive_one, _phase_blocker_kinds, archived_line, as_it_stands, as_it_stands_lines
from wf_cold import linked as cold_linked
from wf_repo_base import _in_worktree_set
from wf_teardown import _parallel_teardown_nested, _teardown_set_repos, leave_worktree


RETIRED_DIR = Path(".claude") / "retired"  # under the main host checkout: outside every repo's tree and .sikstack/


def retire_handoff(args: argparse.Namespace, tokens: list):
    """None, or the exit code of this `phase archive <P>` run in the main host checkout instead: typed inside a worktree
    set, on a phase with an execution block (as this disk reads it). The main checkout runs it as its own command (its
    workspace, its link and checkout id, so a lease's parent rule holds unchanged), before this checkout's cloud boundary
    takes a lock or opens a journal in a folder the retire removes. Then the line that tells the session to leave it."""
    if (args.cmd != "phase archive" or not isinstance(getattr(args, "phase", None), str) or NESTED is None
            or MAIN_HOST is None or not _in_worktree_set()):
        return None
    probe = copy.copy(args)
    try:
        normalize_id_args(probe)
        data = read_json(require_phase(probe.phase) / "phase.json")
    except (SystemExit, OSError, ValueError):
        return None  # the command's own run names what is wrong
    if not phase_execution(data):
        return None
    print(f"phase archive {probe.phase}: it has its own worktree set, so this runs in the main host checkout, {MAIN_HOST}, "
          "as it would there", flush=True)
    env = {key: value for key, value in os.environ.items() if key != ROOT_ENV}
    code = subprocess.run([sys.executable, str(ENGINE), *tokens], cwd=str(MAIN_HOST), env=env).returncode
    if code == 0 and not os.path.isdir(str(HOST_ROOT)):
        print(f"this session's folder, {HOST_ROOT}, was removed with the set: leave it now ({leave_worktree()}), then work from "
              f"the main checkout, {MAIN_HOST}")
    return code


def _folder_commits(span: str, phase_id: str) -> list:
    """`git log` of `span` on the phase's folder in the workflow repo, one `<sha> <subject>` per commit."""
    proc = _git(["log", "--format=%h %s", span, "--", f"works/phases/active/{phase_id}"], check=False)
    if proc.returncode != 0:
        raise SystemExit(f"phase archive {phase_id} refused -- nothing was removed: git could not compare the phase folder "
                         f"({span}): {(proc.stderr or proc.stdout).strip() or f'exit {proc.returncode}'}")
    return proc.stdout.splitlines()


def _record_side(branch: str, phase_id: str, rerun: str = ""):
    """Which copy of the phase folder the local retire archives: `(take_branch, why)`. The branch's only when it holds
    commits on the folder that this checkout's HEAD lacks and HEAD holds none the branch lacks; this checkout's when
    the branch holds none HEAD lacks. Both sides with their own commits on it: refused, nothing removed -- either copy
    alone would lose the other's committed changes."""
    on_branch = _folder_commits(f"HEAD..refs/heads/{branch}", phase_id)
    on_main = _folder_commits(f"refs/heads/{branch}..HEAD", phase_id)
    if on_branch and on_main:
        listing = lambda rows: "\n".join(f"  {row}" for row in rows)
        raise SystemExit(
            f"phase archive {phase_id} refused -- nothing was removed: the phase folder changed on both sides, so either copy "
            f"alone would lose the other's committed changes.\n"
            f"on the phase branch {branch}, not in this checkout ({len(on_branch)}):\n{listing(on_branch)}\n"
            f"in this checkout, not on {branch} ({len(on_main)}):\n{listing(on_main)}\n"
            f"merge the branch here first: git -C {shlex.quote(str(ROOT))} merge {shlex.quote(branch)} (a conflict in "
            f"works/phases/active/{phase_id}/: keep the side you want; in a generated works/ file: take either side), commit "
            f"the merge, run {WORKFLOW_CMD} worktree merge-finish (it regenerates those files) and commit, then re-run "
            f"{WORKFLOW_CMD} phase archive {phase_id}{rerun}")
    if on_branch:
        return True, (f"the phase branch {branch}'s copy: it has {len(on_branch)} commit(s) on the phase folder this checkout "
                      f"lacks, and this checkout has none it lacks")
    if on_main:
        return False, (f"this checkout's copy: it has {len(on_main)} commit(s) on the phase folder the phase branch {branch} "
                       f"lacks, and the branch has none it lacks")
    return False, f"this checkout's copy: neither it nor the phase branch {branch} has a commit on the phase folder the other lacks"


def _branch_copy(branch: str, phase_id: str) -> Path:
    """A fresh temporary folder holding `<P>/`: the phase branch's copy of the phase folder, byte for byte."""
    folder = f"{_repo_prefix()}works/phases/active/{phase_id}/"
    names = _git(["ls-tree", "-r", "-z", "--full-tree", "--name-only", f"refs/heads/{branch}", folder]).stdout.split("\0")
    tmp = Path(tempfile.mkdtemp(prefix="sikstack-retire-"))
    for name in filter(None, names):
        proc = subprocess.run(["git", "cat-file", "blob", f"refs/heads/{branch}:{name}"], cwd=str(ROOT), capture_output=True)
        if proc.returncode != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            raise SystemExit(f"phase archive {phase_id} refused -- nothing was removed: git could not read {name} on {branch} "
                             f"({proc.stderr.decode('utf-8', 'replace').strip()})")
        target = tmp / phase_id / name[len(folder):]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(proc.stdout)
    return tmp


def _ensure_retired_excluded() -> None:
    """Hide RETIRED_DIR in the main host checkout: one line in its common info/exclude (never a tracked .gitignore),
    unless git already ignores it there."""
    rel = RETIRED_DIR.as_posix()
    if _git(["check-ignore", "-q", f"{rel}/probe"], cwd=MAIN_HOST, check=False).returncode == 0:
        return
    exclude = _git_dir(common=True, cwd=MAIN_HOST) / "info" / "exclude"
    engine_mutation()
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    sep = "" if not existing or existing.endswith("\n") else "\n"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text(f"{existing}{sep}# sikstack: worktree-only files phase archive saved from a retired worktree set\n/{rel}/\n",
                       encoding="utf-8")


def _save_ignored(phase_id: str, slug: str, host_wt, ignored: list):
    """Move each `(checkout, entry)` of `ignored` into a new folder under RETIRED_DIR, at its path relative to the host
    worktree (path APIs only: a name may hold any byte). `(folder, [relative paths])`."""
    engine_mutation()
    base = MAIN_HOST / RETIRED_DIR
    dest, k = base / f"{phase_id}-{slug}", 2
    while os.path.lexists(str(dest)):
        dest, k = base / f"{phase_id}-{slug}_{k}", k + 1
    _ensure_retired_excluded()
    host_real = os.path.realpath(str(host_wt)) if host_wt else None
    rels = []
    for where, entry in ignored:
        name = entry.rstrip("/")
        inside = os.path.relpath(os.path.realpath(str(where)), host_real) if host_real else os.pardir
        rel = Path(name) if inside == os.curdir else Path(inside, name) if not inside.startswith(os.pardir) else Path(Path(where).name, name)
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(os.path.join(str(where), name), str(target))
        rels.append(rel.as_posix() + ("/" if entry.endswith("/") else ""))
    return str(dest), rels


def _saved_folders(phase_id: str, slug: str) -> list:
    """The folders under RETIRED_DIR the engine itself names for this phase: `<P>-<slug>` and `<P>-<slug>_<N>` with N
    ASCII digits (real folders only, never a symlink); any other name is not listed. The retire reads it before it
    removes anything. Which run or lifecycle filled each is not known, and not claimed."""
    base = MAIN_HOST / RETIRED_DIR
    if base.is_symlink() or not base.is_dir():
        return []
    stem = f"{phase_id}-{slug}"

    def engine_named(name: str) -> bool:
        suffix = name[len(stem) + 1:]
        return name == stem or (name.startswith(stem + "_") and suffix.isascii() and suffix.isdigit())

    return [str(entry) for entry in base.iterdir()
            if engine_named(entry.name) and not entry.is_symlink() and entry.is_dir()]


def _tip(main, branch: str):
    proc = _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=main, check=False)
    return proc.stdout.strip() or None


def set_branches(execution: dict) -> list:
    """Each product branch the phase's worktree set stamped and its repo still has, before the retire: `repo` (None: the
    host), `branch`, `ahead` (its commits beyond the base it was cut from; None when they cannot be counted) and
    `dropped`: the retire deletes it, since the set made it and it holds no commit."""
    rows = [(None, HOST_ROOT, execution.get("host_branch"), execution.get("host_base_sha"), execution.get("host_branch_created") is True)]
    rows += [(repo["name"], repo["main"], repo["branch"], repo["base_sha"], repo["created"]) for repo in _teardown_set_repos(execution)]
    out = []
    for name, main, branch, base, created in rows:
        if not isinstance(branch, str) or not branch or (main is not None and _tip(main, branch) is None):
            continue
        count = _git(["rev-list", "--count", f"{base}..refs/heads/{branch}"], cwd=main, check=False) if main is not None and base else None
        ahead = int(count.stdout) if count is not None and count.returncode == 0 else None
        out.append({"repo": name, "branch": branch, "ahead": ahead, "dropped": created and ahead == 0})
    return out


def phase_retire_archive(args: argparse.Namespace, pdir: Path) -> None:
    """The retire (_retire_archive). Given the operator's words, every refusal's rerun line carries them, quoted for the
    shell, so a second run never ends the phase without them."""
    try:
        _retire_archive(args, pdir)
    except SystemExit as stop:
        if args.words is None or not isinstance(stop.code, str):
            raise
        bare = f"{WORKFLOW_CMD} phase archive {args.phase} --force"
        full = f"{bare} --words={shlex.quote(args.words)}"
        raise SystemExit(stop.code.replace(bare, full) if bare in stop.code
                         else f"{stop.code}\nthen run it again, with the operator's words: {full}") from None


def _retire_archive(args: argparse.Namespace, pdir: Path) -> None:
    """`phase archive <P>` on a phase with an execution block: its blockers read on the record it archives (`--force`
    skips them; a recorded open PR is advice, as for any archive), the retire, then that one record archived with what
    the retire kept in its manifest (`retired`: the record's source, the saved folder relative to the main host checkout,
    each kept branch and its tip)."""
    data = read_json(pdir / "phase.json")
    phase_id, execution = data["id"], phase_execution(data)
    branch = execution.get("branch")
    if NESTED is None:
        raise SystemExit(f"phase archive {phase_id} refused: it has its own worktree ({branch}); at root, merge it and run "
                         f"{WORKFLOW_CMD} worktree teardown {phase_id} first (nothing was written)")
    if _in_worktree_set():  # the entry hands the set's own phase off (retire_handoff); any other is the main checkout's
        raise SystemExit(f"phase archive {phase_id} refused: its worktree set is retired from the main host checkout: cd {MAIN_HOST} "
                         f"&& {WORKFLOW_CMD} phase archive {phase_id}{' --force' if args.force else ''} (nothing was written)")
    if not branch:
        raise SystemExit(f"phase {phase_id} has a parallel execution block with no branch; fix phase.json first (nothing was written)")
    cloud, branch_exists = cold_linked(), _branch_exists(branch)
    # the record's side: linked, sikstack's copy is the only one (the phase branch holds no truth there); local, _record_side
    take_branch, why = (_record_side(branch, phase_id, " --force" if args.force else "") if not cloud and branch_exists
                        else (False, None))
    tmp = _branch_copy(branch, phase_id) if take_branch else None
    try:
        record = tmp / phase_id if tmp else pdir
        kinds = [] if args.force else _phase_blocker_kinds(record)
        blockers = [text for kind, text in kinds if kind not in ("pr", "set")]
        if blockers:
            raise SystemExit(f"phase {phase_id} is not archivable ({'; '.join(blockers)}). Finish/review it, or use --force for exceptional cleanup.")
        if tmp:
            dirty = _git(["status", "--porcelain", "--untracked-files=all", "--", f"works/phases/active/{phase_id}"]).stdout.rstrip()
            if dirty:
                raise SystemExit(f"phase archive {phase_id} refused -- nothing was removed: the phase branch {branch}'s copy of "
                                 f"{phase_id} is the one archived (only it has commits on the folder the other side lacks), but this checkout's copy "
                                 f"({shown(pdir)}) has changes git has not committed; discard them, or commit them and merge {branch} "
                                 f"here, then re-run:\n{dirty}")
        stamp = phase_execution(read_json(record / "phase.json")) or execution  # a repo add-repo stamped on the branch counts
        slug = slugify(data.get("name", phase_id))
        folders = _saved_folders(phase_id, slug)  # read before anything is removed; after it, only strings
        stands = as_it_stands(record, args.words, set_branches(stamp)) if args.words is not None else None  # so is this
        result = _parallel_teardown_nested(args, pdir, data, stamp, branch, branch_exists, False, cloud=cloud,
                                           retire={"save": lambda ignored: _save_ignored(phase_id, slug, stamp.get("host_worktree"), ignored)})
        if tmp:
            engine_mutation(pdir)
            shutil.rmtree(pdir)
            shutil.move(str(record), str(pdir))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    data = read_json(pdir / "phase.json")
    old = data.pop("execution", None)
    write_json(pdir / "phase.json", data)
    append_event("phase_parallel_torndown", phase=phase_id, branch=branch, host_branch=stamp.get("host_branch"), retired=True,
                 execution=old or stamp)
    saved = result["saved"]  # this run's folder only (None when it saved nothing): a new name, so not yet in folders
    folders += [saved] if saved else []
    retired = {"record": f"phase branch {branch}" if tmp else "this checkout",
               "saved_files": os.path.relpath(saved, str(MAIN_HOST)) if saved else None,
               "kept_branches": [{"repo": label, "branch": name, "tip": _tip(main, name)} for label, main, name in result["kept"]]}
    dest = _archive_one(pdir, forced=args.force, retired=retired, stands=stands)
    rebuild_index_and_state()
    for kind, text in kinds:
        if kind == "pr":
            print(f"advice: {phase_id}: {text}; archived anyway, so next no longer lists it")
    if folders:
        print(f"this phase's saved folders: {', '.join(sorted(folders))}")
    if why:
        print(f"record: {why}; one archive")
    print(f"archived phase {phase_id}: {archived_line(phase_id, dest)}")
    for line in as_it_stands_lines(phase_id, stands) if stands else []:
        print(line)
    if cloud:
        print("the execution block and its lease leave sikstack with the archive's move in this command's one batch")
    else:
        print(f"the workflow repo changed ({shown(pdir)} moved to archived/) -- commit it; nothing was pushed or merged")
