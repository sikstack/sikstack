"""`phase restore <P>` (P130-3g): bring an archived phase back to works/phases/active/<P>/ as it was archived.

The record is the archived copy, byte for byte (status, slices, review, the pr block); only an `execution` block is
dropped (an archive pops it already, so this is for an older install's copy), and `archive_manifest.json` and the block of
a phase closed as it stands (wf_card.AS_IT_STANDS) leave the folder, their facts kept in the `phase_restored` event. In a
linked checkout the archived folder is cold (kept only in sikstack): it is read whole into the cache (wf_cold.folder),
copied to active/, and its archived paths are marked as this command's own deletes, so the commit step sends one move per file (archived -> active) in this command's batch. A restored
phase runs on the default stream; putting it back in a worktree is `worktree start`'s, from `planned` only. Its last
lines name each branch that holds its unmerged work and, where the checkout holds none of a repo's, the switch to one
(_work_lines)."""
from __future__ import annotations

import os
import shlex
import shutil
from pathlib import Path

from wf_store import ROOT, shown, WORKFLOW_CMD
from wf_gitio import _git
from wf_model import ACTIVE, PHASE_ID_RE, _main_host_checkout, nested_repos, read_json
from wf_stamp import engine_mutation, write_json
from wf_ids import all_active_phases, append_event, archived_phase_ids
from wf_select import current_stream
from wf_section import rebuild_index_and_state
from wf_card import AS_IT_STANDS
from wf_cold import ARCHIVED_REL, CACHE, archived_phase_dir, base_files, folder, linked
from wf_pr import phase_pr
from wf_pr_record import work_branches


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cloud_checkout": (
        'cloud_cold_removed',
    ),
}

RESTORE_REFUSED = "nothing was written"


def _restore_refuse(phase_id: str, why: str) -> None:
    raise SystemExit(f"phase restore {phase_id}: refused -- {why} -- {RESTORE_REFUSED}")


def _restore_source(phase_id: str):
    """(the archived folder's ROOT-relative path, a folder to read it whole from), or a refusal."""
    rel = archived_phase_dir(phase_id)
    if rel is None:
        if phase_id in archived_phase_ids():
            _restore_refuse(phase_id, f"{phase_id} is archived, but no archived phase.json of it can be read here (an "
                                      "archive folder kept only by name, or an unreadable record)")
        _restore_refuse(phase_id, f"{phase_id} is not archived (no folder under {ARCHIVED_REL} holds its phase.json)")
    name = rel[len(ARCHIVED_REL):] if rel.startswith(ARCHIVED_REL) else ""
    if not name or "/" in name or name in (".", ".."):  # a folder name from sikstack's paths: never a path out of archived/
        _restore_refuse(phase_id, f"its archive folder {rel!r} is not a folder name under {ARCHIVED_REL}")
    src = folder(rel)
    if src is None or not (src / "phase.json").is_file():
        _restore_refuse(phase_id, f"{rel}/phase.json is neither on this disk nor in sikstack")
    return rel, src


def _live_set_lines(execution: dict) -> list:
    """An older archive kept its execution block with its worktree set still up, and no command retires
    that set once the block is dropped: when its host worktree is still on disk, the lines naming it, the `git worktree
    remove` command of each of its worktrees still on disk, in the teardown's order (repo worktrees, the nested one, the
    host one), and one line naming the set's branches as kept, with no delete command (a phase branch may hold slice
    progress the restored record lacks). Words only; nothing is run."""
    host_wt = execution.get("host_worktree")
    if not isinstance(host_wt, str) or not host_wt or not os.path.isdir(host_wt):
        return []
    q = shlex.quote
    worktrees, branches = [], []
    repos = execution.get("repos") if isinstance(execution.get("repos"), dict) else {}
    for value in repos.values():
        wt = value.get("worktree") if isinstance(value, dict) else None
        if isinstance(wt, str) and wt and os.path.isdir(wt):
            main = _main_host_checkout(Path(wt))
            worktrees.append((main, wt))
            if isinstance(value.get("branch"), str) and value["branch"]:
                branches.append((main, value["branch"]))
    nested = execution.get("worktree")
    if isinstance(nested, str) and nested and os.path.isdir(nested):
        worktrees.append((ROOT, nested))
    host = _main_host_checkout(Path(host_wt))
    worktrees.append((host, host_wt))
    if isinstance(execution.get("host_branch"), str) and execution["host_branch"]:
        branches.append((host, execution["host_branch"]))
    if isinstance(execution.get("branch"), str) and execution["branch"]:
        branches.append((ROOT, execution["branch"]))
    branches = [(cwd, name) for cwd, name in branches
                if _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{name}"], cwd=cwd, check=False).returncode == 0]
    return ([f"its worktree set is still on disk at {host_wt} (the dropped execution block named it; the phase_restored event "
             "keeps the block): no command retires it now, so remove it by hand once nothing in it is wanted (git worktree "
             "remove deletes its ignored files):"]
            + [f"  git -C {q(str(cwd))} worktree remove {q(wt)}" for cwd, wt in worktrees]
            + ([f"kept: {', '.join(f'{q(name)} (in {q(str(cwd))})' for cwd, name in branches)} -- merge or delete them "
                "yourself; a phase branch may hold slice progress the restored record lacks"] if branches else []))


def _work_lines(phase_id: str, data: dict, manifest) -> list:
    """Where the restored phase's unmerged work is (wf_pr_record.work_branches), a line per repo; and each branch the retire
    of its worktree set kept that the phase never recorded, with the `pr branch` that records it: a pass reads only those."""
    rows = work_branches(phase_id, data)
    known = {(e.get("repo"), e.get("branch")) for e in (phase_pr(data) or {}).get("branches", [])}
    retired = manifest.get("retired") if isinstance(manifest, dict) else None
    lines, multi = [row["text"] for row in rows], bool(nested_repos())
    for kept in (retired.get("kept_branches") or []) if isinstance(retired, dict) else []:
        label, branch = str(kept.get("repo")), kept.get("branch")
        repo = label[len("repo "):] if label.startswith("repo ") else None
        if label == "workflow" or (repo, branch) in known:
            continue
        for row in work_branches(phase_id, {**data, "pr": {"branches": [{"repo": repo, "branch": branch}]}}):
            flag = f" --repo {repo}" if repo else ""
            lines.append(row["text"] + ("" if multi and not repo else
                         f"; no record names it: then {WORKFLOW_CMD} pr branch {phase_id}{flag} --name {shlex.quote(branch)}"))
    return lines


def cmd_phase_restore(args: argparse.Namespace) -> None:
    """`phase restore <P>`: the archived phase back under active/, refused with nothing written when the id is already
    active, is not archived, or this is a parallel stream (a worktree phase's own checkout)."""
    phase_id = args.phase
    if not isinstance(phase_id, str) or not PHASE_ID_RE.fullmatch(phase_id):
        raise SystemExit(f"phase restore: {phase_id!r} is not a phase id -- {RESTORE_REFUSED}")
    dest = ACTIVE / phase_id
    if dest.exists():
        _restore_refuse(phase_id, f"{phase_id} is already active ({shown(dest)})")
    stream = current_stream(all_active_phases())
    if stream is not None:
        _restore_refuse(phase_id, f"this checkout is on the parallel stream {stream}; a restored phase runs on the default "
                                  "stream: run it from the main checkout")
    rel, src = _restore_source(phase_id)
    data = read_json(src / "phase.json")
    if data.get("id") != phase_id:
        _restore_refuse(phase_id, f"{rel}/phase.json names {data.get('id')!r}, not {phase_id}")
    try:
        manifest = read_json(src / "archive_manifest.json") if (src / "archive_manifest.json").is_file() else None
    except (OSError, ValueError):
        manifest = None
    engine_mutation(dest)
    if linked():
        held = sorted(r for r in base_files() if r.startswith(rel + "/"))
        shutil.copytree(str(src), str(dest), copy_function=shutil.copyfile)  # the cache's copies are read-only (0444)
        for gone in (ROOT / rel, CACHE / rel):
            if gone.is_dir():
                shutil.rmtree(str(gone))
        cloud_cold_removed(held)
    else:
        shutil.move(str(ROOT / rel), str(dest))
    (dest / "archive_manifest.json").unlink(missing_ok=True)
    execution, stands = data.pop("execution", None), data.pop(AS_IT_STANDS, None)
    if execution is not None or stands is not None:
        write_json(dest / "phase.json", data)
    append_event("phase_restored", phase=phase_id, archive_path=rel, manifest=manifest,
                 **({"execution": execution} if execution is not None else {}),
                 **({AS_IT_STANDS: stands} if stands is not None else {}))
    rebuild_index_and_state()
    review = (data.get("review") or {}).get("status")
    print(f"restored phase {phase_id}: {shown(dest)}, from {rel} (status {data.get('status')}, review {review}; "
          "its record as archived" + (", the execution block dropped" if execution is not None else "")
          + (", the words it was closed on kept in the phase_restored event" if stands is not None else "") + ")")
    print(f"it runs on the default stream: {WORKFLOW_CMD} next lists it; {WORKFLOW_CMD} phase archive {phase_id} archives it again")
    for line in _work_lines(phase_id, data, manifest) + (_live_set_lines(execution) if isinstance(execution, dict) else []):
        print(line)
