"""A phase stream's place and the default checkout's (with the fold's own check of it), `agenda-delete`, and an
agenda's link to a phase and its unlink."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from wf_store import HOST_ROOT, NESTED, ROOT, shown, WORKFLOW_CMD
from wf_model import ACTIVE, AGENDA, ARCHIVE_FOLDER_ID_RE, MAIN_HOST, read_json, WORKS
from wf_stamp import engine_mutation, write_json
from wf_ids import all_active_phases, append_event, archived_phase_ids, phase_execution, phase_in_flight
from wf_gitio import _git, _git_available, _ls_tree, _phase_json_at_ref, _repo_prefix, _rev_parse
from wf_select import current_stream, git_current_branch
from wf_section import _default_checkout_root, rebuild_index_and_state
from wf_cold import hydrate as cold_hydrate

from wf_agenda import (
    _agenda_link_holders, _agenda_link_shown, _agenda_link_value, _agenda_named, _agenda_str, _agenda_value_text,
    ENTRY_UNFOLDED, _plural,
)


# The fold (P72): 0.3.0 retired deferred jobs, so an install's leftover works/deferred/ is carried onto the agenda
# once, by agenda-fold, for any install. Each open job lands where the operator triages it, exactly once: linked to an
# agenda still in an active view (Open, In progress or Proposed, an older stored Deferred among them) it is an item on
# that agenda; otherwise (no link, or a link to a Solved, Dropped or missing agenda) it becomes its own Proposed
# agenda, its item naming the old link. The first item (kind issue, author agent:fold)
# carries the job: its id, title, source, reason, trigger, created date (and old link) in `job` and in the body, and
# its brief when it differs from the brief the old engine wrote. Each job, open or closed, leaves one
# `deferred_folded` event naming its end; then works/deferred/ and works/deferred.md are removed. All or none: every
# job is read before the first write. The fold runs only on the default checkout (`_fold_elsewhere`): a fold on
# another branch or worktree would mint a second set of ids for the same jobs, so each would show twice after a merge.
DEFERRED = WORKS / "deferred"


def _fold_default_branch():
    """The default branch's name for the fold: origin/HEAD's target, else a local main, else a local master, else
    None (no git, or neither resolves: the branch rule is then not applied)."""
    proc = _git(["symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], check=False)
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip().split("/", 1)[-1]
    for name in ("main", "master"):
        if _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{name}"], check=False).returncode == 0:
            return name
    return None


def _fold_elsewhere():
    """`(why, place)` when this checkout is not the default one, else None. The fold runs once, on the default
    checkout: on a parallel stream's branch (`current_stream`, which holds in a clone too), in a linked worktree (a
    nested install's worktree set, or a worktree of the workflow repo) or on any branch other than the default one, a
    fold would mint its own ids for jobs the default checkout folds too. No git: one checkout, so None."""
    if not _git_available():
        return None
    default = _fold_default_branch()
    place = _agenda_default_place(default)
    stream = current_stream(all_active_phases())
    if stream:
        return f"this checkout is the parallel stream {stream}", place
    in_set = HOST_ROOT is not None and MAIN_HOST is not None and os.path.realpath(str(HOST_ROOT)) != os.path.realpath(str(MAIN_HOST))
    if in_set or _default_checkout_root() is not None:
        return "this checkout is a linked worktree, not the default checkout", place
    branch = git_current_branch()
    if branch and default and branch != default:
        return f"this checkout is on branch {branch}, not the default branch {default}", place
    return None


def _validate_unfolded(errors: list, warnings: list) -> None:
    """An install that still holds works/deferred/: an ERROR while it holds an open job (this engine reads none,
    so the work would be lost from every view until the fold), a WARNING when only closed jobs or the old
    works/deferred.md are left. Both name the fold. Off the default checkout (`_fold_elsewhere`) it is one WARNING
    naming where the fold runs: the default checkout holds the same jobs and fails there, and this checkout drops
    works/deferred/ when it merges the default branch, so nothing here is lost and nothing here should fold."""
    if not DEFERRED.exists() and not (WORKS / "deferred.md").exists():
        return
    base = DEFERRED / "open"
    count = sum(1 for d in base.iterdir() if d.is_dir()) if base.is_dir() else 0
    elsewhere = _fold_elsewhere()
    if elsewhere is not None:
        warnings.append(f"works/deferred/ is left from deferred jobs ({_plural(count, 'open job')}): run {WORKFLOW_CMD} "
                        f"{ENTRY_UNFOLDED} once, on {elsewhere[1]}, never here ({elsewhere[0]}); this checkout drops "
                        f"works/deferred/ when it merges the default branch")
    elif count:
        errors.append(f"works/deferred/ holds {count} open deferred job{'s' if count != 1 else ''}, which this engine "
                      f"no longer reads (deferred jobs are retired): run {WORKFLOW_CMD} {ENTRY_UNFOLDED} once, on this "
                      f"default checkout (each becomes a Proposed agenda, or an item on the Open or Proposed agenda it was linked to, whose first item carries it)")
    else:
        warnings.append(f"works/deferred/ or works/deferred.md is left from deferred jobs, with no open job: run "
                        f"{WORKFLOW_CMD} {ENTRY_UNFOLDED} on this default checkout to record the closed jobs as events and remove it")


def _agenda_set_link(holder: dict, aid) -> None:
    """Write one phase's or job's link: `aid` sets `"agenda"`, None removes the key (present only while linked).
    The file is read again here and nothing else in it changes. An evicted archived phase.json is brought back to
    its place first (wf_cold.hydrate); the commit step puts it, and the eviction takes it off again."""
    if holder.get("place") == "archived":
        cold_hydrate(holder["path"])
    data = read_json(holder["path"])
    if aid is None:
        data.pop("agenda", None)
    else:
        data["agenda"] = aid
    write_json(holder["path"], data)


def _agenda_stream_place(execution: dict) -> str:
    """Where to type a command for the phase stamped with `execution` (P66 F5): the checkout of its branch, with the
    path WORKFLOW_CMD runs from when the stamp records it (a nested pair's host worktree, else the worktree's root)."""
    branch = execution.get("branch")
    path = execution.get("host_worktree") if NESTED is not None else execution.get("worktree")
    if isinstance(path, str) and path and NESTED is None and _repo_prefix():
        path = os.path.join(path, _repo_prefix().rstrip("/"))
    return f"the checkout of branch {branch}" + (f" ({path})" if isinstance(path, str) and path else "")


def _agenda_default_place(base=None) -> str:
    """Where to type a command for a default-stream phase, seen from a phase worktree or a clone of its branch: the
    default checkout's path when this checkout is one of its linked worktrees (nested: the main host checkout, where
    WORKFLOW_CMD runs from), and the default branch's name (`execution.base_branch`), which that checkout must be on.
    A display detail only: no ownership answer reads the default checkout (P66 F6)."""
    root = _default_checkout_root()
    branch = f"branch {base}" if base else None
    if root is not None:
        path = MAIN_HOST if HOST_ROOT is not None and MAIN_HOST is not None else root
        return f"the default checkout ({path}" + (f", {branch})" if branch else ")")
    return f"the default checkout ({branch})" if branch else "the default checkout"


def _agenda_archived_holds(names, phase_id: str) -> bool:
    """True when one of the archive folder names is `phase_id`'s (`<yyyymmdd>_<hhmmss>_<id>_<slug>`)."""
    for name in names:
        match = ARCHIVE_FOLDER_ID_RE.search(Path(name).name)
        if match and match.group(1) == phase_id:
            return True
    return False


def _git_lines_in(args: list, lines: list) -> str:
    """Run one git command in ROOT with `lines` on stdin (a `cat-file --batch-check` query); its stdout, or ""."""
    try:
        proc = subprocess.run(["git", *args], cwd=str(ROOT), input="".join(f"{line}\n" for line in lines),
                              capture_output=True, text=True)
    except Exception:  # noqa: BLE001 - an unreadable history is "cannot tell", never a crash
        return ""
    return proc.stdout if proc.returncode == 0 else ""


def _git_blobs(oids: list) -> dict:
    """`{oid: bytes}` for blob ids, read in one `git cat-file --batch` (header `<oid> <type> <size>`, then the bytes)."""
    if not oids:
        return {}
    try:
        proc = subprocess.run(["git", "cat-file", "--batch"], cwd=str(ROOT), input="".join(f"{o}\n" for o in oids).encode(),
                              capture_output=True)
    except Exception:  # noqa: BLE001
        return {}
    out, pos, blobs = proc.stdout, 0, {}
    while pos < len(out):
        end = out.find(b"\n", pos)
        if end < 0:
            break
        head = out[pos:end].decode(errors="replace").split()
        pos = end + 1
        if len(head) != 3 or not head[2].isdigit():
            continue  # `<oid> missing`
        size = int(head[2])
        blobs[head[0]] = out[pos:pos + size]
        pos += size + 1
    return blobs


def _git_blob_ids(shas: list, rel: str) -> list:
    """The blob id of the repo path `rel` at each commit in `shas` (None where the commit lacks it), in one query."""
    if not shas:
        return []
    out = _git_lines_in(["cat-file", "--batch-check=%(objectname) %(objecttype)"], [f"{sha}:{rel}" for sha in shas]).splitlines()
    if len(out) != len(shas):
        return [None] * len(shas)
    return [line.split()[0] if line.endswith(" blob") else None for line in out]


_AGENDA_CUTS = {}  # stream -> _agenda_stream_cut's answer, found once per command


def _agenda_stream_cut(stream: str) -> dict:
    """The cut of the phase stream `stream` (P66 F6), from this branch's own history only: the commit that stamped
    it, which the branch starts from (`worktree start` / `phase reopen` commit the stamp on the default branch and
    cut the branch from that commit). It is the newest commit on HEAD's first-parent line whose copy of the
    stream's phase carries `execution.branch == stream` while its first parent's copy does not (absent, unstamped,
    or another branch), or carries it torn down (`worktree` null: v101's teardown kept the block, today's clears it; and a
    nested `phase reopen` may stamp the same name again, so the latest stamp is the cut). Found once per command.
    `{"sha", "chain", "parents", "active", "archived"}` -- `chain` is HEAD's first-parent line from HEAD down to
    the commit after the cut -- or `{"unknown": why}` when the cut cannot be found (no git, no commit, a shallow
    history that stops before it, no committed stamp)."""
    if stream in _AGENDA_CUTS:
        return _AGENDA_CUTS[stream]
    answer = _agenda_find_cut(stream)
    _AGENDA_CUTS[stream] = answer
    return answer


def _agenda_find_cut(stream: str) -> dict:
    own = next((p for p in all_active_phases() if (phase_execution(p) or {}).get("branch") == stream), None)
    if own is None:
        return {"unknown": f"no active phase here is stamped with {stream}"}
    if not _git_available():
        return {"unknown": f"git cannot read this checkout's history, so the commit that stamped {stream} cannot be found"}
    proc = _git(["rev-list", "--first-parent", "--parents", "HEAD"], check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"unknown": f"this checkout has no commit, so the commit that stamped {stream} cannot be found"}
    parents = {}
    for line in proc.stdout.splitlines():
        parts = line.split()
        if parts:
            parents[parts[0]] = parts[1:]
    head = proc.stdout.split()[0]
    line, seen, sha = [], set(), head
    while sha in parents and sha not in seen:
        line.append(sha)
        seen.add(sha)
        sha = parents[sha][0] if parents[sha] else None
    prefix = _repo_prefix()
    blobs = _git_blob_ids(line, f"{prefix}works/phases/active/{own['id']}/phase.json")
    texts = _git_blobs(sorted({b for b in blobs if b}))
    states = {}
    for oid, raw in texts.items():
        try:
            execution = phase_execution(json.loads(raw.decode("utf-8"))) or {}
        except ValueError:
            execution = {}
        states[oid] = (execution.get("branch"), execution.get("worktree"))
    unset = (None, None)
    shallow_file = _git(["rev-parse", "--git-path", "shallow"], check=False).stdout.strip()
    shallow_path = Path(shallow_file) if shallow_file and os.path.isabs(shallow_file) else ROOT / shallow_file if shallow_file else None
    boundary = set(shallow_path.read_text(encoding="utf-8").split()) if shallow_path is not None and shallow_path.is_file() else set()
    for i, sha in enumerate(line):
        branch, worktree = states.get(blobs[i], unset)
        if branch != stream:
            continue
        if i + 1 < len(line):
            before_branch, before_worktree = states.get(blobs[i + 1], unset)
            if before_branch == stream and not (before_worktree is None and worktree is not None):
                continue
        elif sha in boundary or not parents.get(sha) and _git(["rev-parse", "--is-shallow-repository"], check=False).stdout.strip() == "true":
            break  # the history stops here (a shallow clone): the stamp may lie further back
        names = lambda folder: _ls_tree(sha, f"works/phases/{folder}/").stdout.split()  # noqa: E731 - full repo paths
        base = (phase_execution(own) or {}).get("base_branch")
        return {"sha": sha, "chain": line[:i], "parents": parents, "base": base if isinstance(base, str) and base else None,
                "active": {Path(n).name for n in names("active")}, "archived": [Path(n).name for n in names("archived")]}
    if boundary or _git(["rev-parse", "--is-shallow-repository"], check=False).stdout.strip() == "true":
        return {"unknown": f"this clone is shallow and its history stops before the commit that stamped {stream}; "
                           f"run git fetch --unshallow here, then run the command again"}
    return {"unknown": f"no commit on this branch's history stamps {stream} (commit the stamp first)"}


def _agenda_cut_row(phase_id: str, cut: dict):
    """Rows 2 to 4 of `agenda_phase_elsewhere`'s table, for an active phase not stamped with this stream: None when
    it is born here (row 4, own), "cut" (row 2: it was there at the cut), or, for row 3 (the oldest commit since the
    cut that holds it is a merge commit), "merged" when one of that merge's other parents holds it (it came from the
    branch merged in) and "inside" when none does (it was first committed inside the merge commit itself). The two
    row-3 answers only choose the advice's words (P66 F9); both are another stream's."""
    if phase_id in cut["active"] or _agenda_archived_holds(cut["archived"], phase_id):
        return "cut"  # row 2: the phase was there at the cut, so it is another stream's
    rel = f"{_repo_prefix()}works/phases/active/{phase_id}/phase.json"
    held = _git_blob_ids(cut["chain"], rel)
    if not held or held[0] is None:
        return None  # row 4: not committed on this branch yet, so born here
    first = max(i for i, blob in enumerate(held) if blob is not None)  # the oldest commit since the cut that holds it
    parents = cut["parents"].get(cut["chain"][first], [])
    if len(parents) < 2:
        return None  # row 4: an ordinary commit of this branch added it, so born here
    return "merged" if any(_git_blob_ids(parents[1:], rel)) else "inside"  # row 3


def _agenda_default_view(phase_id: str, base):
    """What the default side holds of `phase_id` NOW, for the advice only (never for ownership): ("active", its
    phase.json or None), ("archived", None), ("removed", None), or None when this checkout cannot see it (it is not
    a linked worktree of the default checkout). The default checkout's folder while it is on the default branch,
    else that branch's tip (`refs/heads/<base>`, shared by every worktree of the repo)."""
    root = _default_checkout_root()
    if root is None:
        return None
    current = _git(["symbolic-ref", "--short", "-q", "HEAD"], cwd=root, check=False).stdout.strip()
    if not base or current == base:
        if not (root / "works").is_dir():
            return None
        held = root / "works" / "phases" / "active" / phase_id / "phase.json"
        if held.is_file():
            try:
                data = read_json(held)
            except (OSError, ValueError):
                data = None
            return "active", data if isinstance(data, dict) else None
        archived = root / "works" / "phases" / "archived"
        names = [d.name for d in archived.iterdir() if d.is_dir()] if archived.is_dir() else []
        return ("archived" if _agenda_archived_holds(names, phase_id) else "removed"), None
    sha = _rev_parse(f"refs/heads/{base}")
    if not sha:
        return None
    if _git(["cat-file", "-e", f"{sha}:{_repo_prefix()}works/phases/active/{phase_id}/phase.json"], check=False).returncode == 0:
        return "active", _phase_json_at_ref(sha, phase_id)
    names = _ls_tree(sha, "works/phases/archived/").stdout.split()
    return ("archived" if _agenda_archived_holds(names, phase_id) else "removed"), None


def agenda_phase_elsewhere(phase_id: str, data: dict, stream="unset"):
    """None when an ACTIVE phase is this checkout's stream's own, else a dict for the advice: `where` (its branch, or
    "the default stream") and `place` (the checkout to type the command in), plus `since` ("archived" or "removed":
    the default side has archived or removed it since this worktree was cut, so nothing can be run; said only of a
    phase that was in the cut) or `unseen` (this checkout cannot see the other side, so the advice says what happens
    if it did either); or `arrived` ("merged" or "inside": row 3's phase, which the default side is not seen holding
    and whose own stamp names no branch in flight, with `place` only; P66 F9); or `unknown` (why this checkout cannot
    tell). The stream rule for agenda links (P66; see GATE_EXEMPT_ADDED_PREFIXES): a link is
    written only into this stream's own phases, because this checkout's copy of another stream's phase.json is
    frozen at the stamp and rewriting it would collide with that stream's own writes at the merge. Deferred jobs
    and archived phases are never stream-scoped.

    On the default stream (`stream` None) every phase is its own except one in flight in its own worktree
    (`phase_in_flight`; a merged and torn down one is history, and the default checkout's again).

    In a phase worktree or a clone of its branch (stream S), first match wins, each fact read from this checkout's
    own files and this branch's own history, which nothing the other side does later can change (P66 F6):

    | # | Fact                                                                                  | P is            |
    |---|---------------------------------------------------------------------------------------|-----------------|
    | 1 | P's phase.json here is stamped with S (`execution.branch == S`)                       | own             |
    | 2 | P's folder (active, or an archive folder for P) is in the tree of the cut: the commit | another stream's|
    |   | that stamped S, which the branch starts from (`_agenda_stream_cut`)                   |                 |
    | 3 | P's phase.json is committed, absent from the cut, and the oldest commit on HEAD's     | another stream's|
    |   | first-parent line since the cut that holds it is a merge commit (another branch's)    |                 |
    | 4 | P is absent from the cut and was added by an ordinary commit of this branch, or is not| own: born here  |
    |   | committed yet                                                                         |                 |
    | 5 | the cut cannot be found (no git, a shallow history that stops before it)              | cannot tell     |

    No row reads the default checkout's folder, the default branch's tip, a remote ref or `base_branch`, so a
    linked worktree and a plain clone give the same answer. The advice may look at the default side (a linked
    worktree's view of it, `_agenda_default_view`), but only to say where, or that nothing can be run.

    The limit (P66 F9): row 3 reads a merge COMMIT. A rebase, a fast-forward or a squash of another branch into the
    phase branch makes no merge commit, so a phase that came in that way reads as born here (row 4); every merge of
    another branch into a phase branch that the workspace's skills make or the engine prints is `git merge --no-ff`,
    which always makes one (the loop worktree's catch-up and worktree add-repo's advice since P66 F10). A phase first
    committed inside a merge commit (no merged parent holds it) reads as row 3 too, and its advice says so.

    A second limit (P66 F10): a phase born on a phase branch (row 4 there) carries no stamp, so once a landing carries
    it to the default branch while that branch's worktree or a clone of it lives on (a loop's checkpoint, or a merged
    branch not yet torn down), the default checkout takes it as its own too. Both sides may then write its link, and
    two different writes conflict on its phase.json at the next landing: link or unlink it from one side only."""
    if stream == "unset":
        stream = current_stream(all_active_phases())
    execution = phase_execution(data) or {}
    branch = execution.get("branch")
    if stream is None:
        return {"where": branch, "place": _agenda_stream_place(execution)} if branch and phase_in_flight(data) else None
    if branch == stream:
        return None  # row 1
    cut = _agenda_stream_cut(stream)
    if "unknown" in cut:
        return {"unknown": cut["unknown"]}  # row 5
    row = _agenda_cut_row(phase_id, cut)
    if row is None:
        return None  # row 4
    base = cut["base"]
    view = _agenda_default_view(phase_id, base)
    if row != "cut" and (view is None or view[0] != "active"):  # row 3, and the default side is not seen holding it
        if branch and phase_in_flight(data):  # its own stamp names the branch whose stream it is
            return {"where": branch, "place": _agenda_stream_place(execution), **({"unseen": True} if view is None else {})}
        return {"arrived": row, "place": _agenda_default_place(base)}  # never "since the cut": it was not in the cut
    if view is None:  # a clone: the place from this copy, and what happens if the other side moved on
        if branch and phase_in_flight(data):
            return {"where": branch, "place": _agenda_stream_place(execution), "unseen": True}
        return {"where": "the default stream", "place": _agenda_default_place(base), "unseen": True}
    state, there = view
    if state != "active":  # row 2 only: it was in the cut, and the default side has archived or removed it since
        return {"where": "the default stream", "place": _agenda_default_place(base), "since": state}
    later = phase_execution(there) or {}
    if later.get("branch") and later.get("branch") != stream and phase_in_flight(there):
        return {"where": later["branch"], "place": _agenda_stream_place(later)}
    return {"where": "the default stream", "place": _agenda_default_place(base)}


def _agenda_elsewhere_fix(hid: str, elsewhere: dict, command: str) -> str:
    """The advice for a phase this checkout may not write (P66 F5, F6, F9), true whatever the other side has done since
    the cut: the exact command and where to type it; or, when this worktree sees that the default side has archived
    or removed a phase that was in the cut, that there is no command to run; or, from a clone, the command and what
    happens then; or, for a phase that came in by a merge commit, that fact and where the command applies."""
    if "unknown" in elsewhere:
        return f"cannot tell whether {hid} is this stream's own phase: {elsewhere['unknown']}"
    if elsewhere.get("since") == "archived":
        return (f"{hid} has been archived in {elsewhere['place']} since this worktree was cut, and an archived phase keeps "
                f"the link it was archived with: there is no command to run")
    if elsewhere.get("since") == "removed":
        return (f"{hid} has been removed from {elsewhere['place']} since this worktree was cut: it holds no link to clear "
                f"and takes none, so there is no command to run")
    gone = (" (where it has been archived or removed, that command is refused and there is nothing to run: an archived "
            "phase keeps the link it was archived with)")
    if elsewhere.get("arrived") == "merged":  # P66 F9: it was not in the cut, so nothing is said of the default side
        return (f"{hid} came onto this branch in a merge commit, so it was created on another branch and is that branch's: "
                f"run {WORKFLOW_CMD} {command} in the checkout of the branch that created it, or in {elsewhere['place']} "
                f"once that branch has landed there" + gone)
    if elsewhere.get("arrived") == "inside":
        return (f"{hid} was first committed inside a merge commit on this branch, which this stream reads as another "
                f"branch's phase: once this branch has landed, run {WORKFLOW_CMD} {command} in {elsewhere['place']}" + gone)
    fix = f"{hid} runs on {elsewhere['where']}; in {elsewhere['place']} run: {WORKFLOW_CMD} {command}"
    if elsewhere.get("unseen"):
        fix += (f" (if {hid} has since been archived or removed on the default stream, that command is refused and there "
                f"is nothing to run: an archived phase keeps the link it was archived with)")
    return fix


def agenda_delete(args: argparse.Namespace) -> None:
    """Delete items, all or none (every id is resolved first): clear the `agenda` key of every phase (active and
    archived) that names one of them, THEN remove the items' folders (their threads with them) -- links first,
    folder last, so a stop between the two leaves no link to a missing item. The phases stay. An active phase of another stream (`agenda_phase_elsewhere`) is never written: its link is left, and the
    output names the command and the checkout that clears it, or says there is none to run (until then validate
    warns of it, dangling). A phase whose stream this checkout cannot tell (no cut in its history:
    `agenda_phase_elsewhere`, row 5) refuses the whole delete before anything is written (P66 F5, F6)."""
    items, _every = _agenda_named(args.agenda_ids)
    ids = {item["id"] for item in items}
    holders = [holder for holder in _agenda_link_holders() if holder["agenda"] in ids]
    stream = current_stream(all_active_phases()) if any(h["place"] == "active" for h in holders) else None
    elsewhere = {}  # phase id -> agenda_phase_elsewhere's answer, for the active phases of another stream
    for holder in holders:
        if holder["kind"] == "phase" and holder["place"] == "active":
            where = agenda_phase_elsewhere(holder["id"], read_json(holder["path"]), stream)
            if where is not None and "unknown" in where:  # never a guess: refused before anything is written
                raise SystemExit(f"agenda-delete refused, nothing was written: cannot tell whether {holder['id']} (linked to "
                                 f"{holder['agenda']}) is this stream's own phase: {where['unknown']}")
            if where is not None:
                elsewhere[holder["id"]] = where
    left = [holder for holder in holders if holder["kind"] == "phase" and holder["id"] in elsewhere and holder["place"] == "active"]
    holders = [holder for holder in holders if holder not in left]
    for holder in holders:
        _agenda_set_link(holder, None)
    for item in items:
        engine_mutation(AGENDA / item["id"])
        shutil.rmtree(AGENDA / item["id"])
    cleared = {item["id"]: [holder for holder in holders if holder["agenda"] == item["id"]] for item in items}
    kept = {item["id"]: [holder for holder in left if holder["agenda"] == item["id"]] for item in items}
    for item in items:
        own = cleared[item["id"]]
        append_event("agenda_deleted", agenda=item["id"], title=_agenda_str(item, "title"), links_cleared=len(own),
                     **({"unlinked": [holder["id"] for holder in own]} if own else {}),
                     **({"links_left": [holder["id"] for holder in kept[item["id"]]]} if kept[item["id"]] else {}))
    rebuild_index_and_state()
    for item in items:
        own = cleared[item["id"]]
        print(f"deleted {item['id']}: {_plural(len(own), 'link')} cleared"
              + (" (its phases stay)" if own else ""))
        for holder in kept[item["id"]]:
            print(f"1 link left on {holder['id']} (another stream): "
                  + _agenda_elsewhere_fix(holder["id"], elsewhere[holder["id"]], f"agenda-unlink --phase {holder['id']}"))


def _agenda_link_target(args: argparse.Namespace, cmd: str) -> dict:
    """The one active phase (`--phase`) that agenda-link or agenda-unlink writes, as an `_agenda_link_holders` dict
    plus `linked` (the key is present); refused in one line otherwise. An archived phase keeps the link it was
    archived with (only agenda-merge and agenda-delete rewrite it), and an active phase of another stream is
    refused (`agenda_phase_elsewhere`)."""
    phase = getattr(args, "phase", None)
    if phase is None:
        raise SystemExit(f"{cmd} needs --phase <phase>")
    path = ACTIVE / phase / "phase.json"
    if not path.is_file():
        if phase in archived_phase_ids():
            raise SystemExit(f"{phase} is archived: an archived phase keeps the link it was archived with")
        raise SystemExit(f"{phase} names no phase")
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{shown(path)} is not readable JSON ({exc.__class__.__name__}): fix it first")
    if not isinstance(data, dict):
        raise SystemExit(f"{shown(path)} is not a JSON object: fix it first")
    where = agenda_phase_elsewhere(phase, data)
    if where is not None:  # the stream rule: only this stream's own phases take a link (agenda_phase_elsewhere)
        command = (f"agenda-link {args.agenda_ids[0]} --phase {phase}" if cmd == "agenda-link" else f"agenda-unlink --phase {phase}")
        raise SystemExit(f"{cmd} refused, nothing was written: " + _agenda_elsewhere_fix(phase, where, command))
    return {"kind": "phase", "id": phase, "path": path, "place": "active", "status": data.get("status"),
            "agenda": data.get("agenda"), "linked": "agenda" in data}


def agenda_link(args: argparse.Namespace) -> None:
    target = _agenda_link_target(args, "agenda-link")
    (item,), _every = _agenda_named(args.agenda_ids)
    aid, hid = item["id"], target["id"]
    if target["agenda"] == aid:
        print(f"{hid} is linked to {aid} already; nothing changed")
        return
    if target["agenda"] is not None and _agenda_link_value(target) is None:  # P66 F8: not an id ("" or not a string)
        raise SystemExit(f"{hid}'s stored \"agenda\" in {shown(target['path'])} is {_agenda_value_text(target['agenda'])}, not an "
                         f"agenda id: {WORKFLOW_CMD} agenda-unlink --phase {hid} removes the key, then link again")
    if target["agenda"] is not None:
        raise SystemExit(f"{hid} is linked to {_agenda_link_shown(target['agenda'])}: unlink it first")
    _agenda_set_link(target, aid)
    append_event("agenda_linked", agenda=aid, phase=hid)
    rebuild_index_and_state()
    print(f"linked {hid} to {aid}")


def agenda_unlink(args: argparse.Namespace) -> None:
    target = _agenda_link_target(args, "agenda-unlink")
    hid = target["id"]
    if not target["linked"]:
        raise SystemExit(f"{hid} is linked to no agenda")
    _agenda_set_link(target, None)
    append_event("agenda_unlinked", agenda=target["agenda"], phase=hid)
    rebuild_index_and_state()
    print(f"unlinked {hid} from {_agenda_link_shown(target['agenda'])}")
