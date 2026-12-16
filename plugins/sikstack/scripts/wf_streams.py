"""Parallel waits and staleness, the streams section, and `rebuild_backlog`."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from wf_store import HOST_ROOT, NESTED, ROOT
from wf_model import slice_closed, WORKS
from wf_stamp import backlog_version_line, write_text
from wf_ids import (
    clean_cell, _host_branch_cell, HOST_DETACHED, phase_execution, phase_in_flight, phase_pinned, status_box,
)
from wf_gitio import (
    _branch_exists, _git, _git_available, _phase_json_at_ref, _phases_at_ref, _repo_prefix, _rev_parse, _slices_at_ref,
)
from wf_select import acceptance_gate_is_open, resolve_current, selectable_slices, stream_phases


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_merge": (
        '_parallel_verdict_pair',
    ),
    "wf_cloud": (
        'cloud_linked',
    ),
}


def _phase_at_worktree(worktree: str, phase_id: str):
    """`(phase data, slices)` of one phase as its worktree's files hold them right now (uncommitted
    progress included), or None when the worktree or its phase folder cannot be read."""
    pdir = Path(worktree) / _repo_prefix() / "works" / "phases" / "active" / phase_id
    try:
        data = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))
        slices = [json.loads((s / "slice.json").read_text(encoding="utf-8"))
                  for s in (sorted((pdir / "slices").iterdir()) if (pdir / "slices").is_dir() else [])
                  if (s / "slice.json").is_file()]
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not all(isinstance(s, dict) for s in slices):
        return None
    slices.sort(key=lambda d: d.get("order", 999999))
    return data, slices


def _phase_progress(phase_like: dict, slices: list) -> tuple:
    """`(current slice id or "none", "n/m")` for one phase as read from some source; n counts closed slices
    (`done` or `dropped`), so a phase with a dropped slice still reads m/m when the rest are done."""
    slices = slices or []
    cur = next((x.get("id") for x in slices if not slice_closed(x)), None)
    return (cur or "none", f"{sum(1 for x in slices if slice_closed(x))}/{len(slices)}")


# A parallel phase's slice `in_progress` with no activity for this long reads `stale` in `## Streams` and in `next`'s
# parallel_phases_elsewhere. Four hours: one executor run, its fix rounds and a full smoke run included, ends well
# inside two, so twice that with nothing written means the session that held the slice ended or sits unseen. It is a
# hint to look, never a refusal, so a generous value costs little and a tight one would cry wolf on a long run.
PARALLEL_STALE_SECONDS = 4 * 3600
STATUS_AT = "status_at"  # slice.json: the time of the slice's last status change (_set_slice_status), parallel_stale's signal
PARALLEL_FACTS = {}  # phase id -> {"waits", "source", "stale"}: filled by streams_section, read by next


# Who each status waits on, for every status the engine defines (PHASE_STATUSES, SLICE_STATUSES): a stop (`pending`,
# a typed stop; `blocked`, a halt naming its blocker) waits on the operator; work started or owed (a slice running, in
# review, or with changes requested: its fix is due) waits on an agent; work not started or finished waits on nobody.
# A phase `in_progress` says nothing by itself: its slices decide.
PARALLEL_PHASE_WAITS = {"planned": "nobody", "in_progress": "nobody", "in_review": "agent", "pending": "operator",
                        "blocked": "operator", "done": "nobody"}
PARALLEL_SLICE_WAITS = {"todo": "nobody", "ready": "nobody", "in_progress": "agent", "in_review": "agent",
                        "changes_requested": "agent", "pending": "operator", "blocked": "operator", "done": "nobody",
                        "dropped": "nobody"}
_WAITS_RANK = ("nobody", "agent", "operator")


def parallel_waits(data: dict, slices: list) -> str:
    """Who a parallel phase waits on: `operator` (the phase or a slice pending or blocked, or an open acceptance
    gate), else `agent` (the phase in review, its review asking for changes, or a slice in_progress, in_review or
    changes_requested), else `nobody`. An unknown status reads `nobody`: `check` refuses it as invalid and names it,
    so the row does not guess at who it waits on."""
    who = [PARALLEL_PHASE_WAITS.get(data.get("status"), "nobody")]
    who += [PARALLEL_SLICE_WAITS.get(s.get("status"), "nobody") for s in slices or []]
    if acceptance_gate_is_open(data):
        who.append("operator")
    if data.get("status") != "done" and (data.get("review") or {}).get("status") == "changes_requested":
        who.append("agent")  # the phase review asked for changes: the fixes are due
    return max(who, key=_WAITS_RANK.index)


def _iso_epoch(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def parallel_stale(slices: list, pdir=None, now=None) -> bool:
    """True when a slice in_progress shows no activity for PARALLEL_STALE_SECONDS. The activity signal is the newest
    mtime among the files in the slice's folder when that folder was read from disk (`pdir`: a worktree's phase
    folder, or this checkout's own) -- an executor writes its result.md there and every status change rewrites
    slice.json -- else, for a copy read from a branch or from sikstack (whose files carry a pull's mtime, not the
    work's), the slice.json's own `status_at` (stamped on every status change, so a slice resumed after a stop is
    fresh), or `started_at` in a slice.json older than that stamp. A slice with no signal is never called stale."""
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    for s in slices or []:
        if s.get("status") != "in_progress":
            continue
        latest = None
        folder = Path(pdir) / "slices" / str(s.get("id")) if pdir is not None else None
        if folder is not None and folder.is_dir():
            try:
                latest = max((f.stat().st_mtime for f in folder.iterdir() if f.is_file()), default=None)
            except OSError:
                latest = None
        if latest is None:
            latest = _iso_epoch(s.get(STATUS_AT) or s.get("started_at"))
        if latest is not None and now - latest > PARALLEL_STALE_SECONDS:
            return True
    return False


def _worktree_phase_moved(worktree: str, phase_id: str) -> bool:
    """True when the phase's records in its worktree (phase.json and every slice.json) differ from the commit its
    branch holds: modified or not yet added. One read-only `git status`, never an index refresh."""
    rel = f"{_repo_prefix()}works/phases/active/{phase_id}/"
    proc = _git(["--no-optional-locks", "status", "--porcelain", "--untracked-files=all", "--",
                 f"{rel}phase.json", f":(glob){rel}slices/*/slice.json"], cwd=worktree, check=False)
    return proc.returncode != 0 or bool(proc.stdout.strip())


def parallel_facts_suffix(phase_id: str) -> str:
    """` (waits=<who> source=<sha|worktree|...>[ stale])` for next's parallel_phases_elsewhere entry, or "" when
    this run's rebuild did not read the phase."""
    facts = PARALLEL_FACTS.get(phase_id)
    if not facts:
        return ""
    return f" (waits={facts['waits']} source={facts['source']}{' stale' if facts['stale'] else ''})"


def streams_section(phases: list, state: dict, live=None) -> list:
    """The `## Streams` table for `backlog.md` (P35.S7): the default stream plus every stamped
    phase still in flight, each read live from where its slices actually advance.

    A parallel phase's slice progress lives on its own branch, so this checkout's copy of it stands
    still until the merge. Each phase read from elsewhere lands in `live` (phase id -> (phase data,
    slices, where it was read)), so `rebuild_backlog` renders its `## Active Phases` row and its
    slice table from the same read. Rows: this checkout's own stream first
    when it is a parallel one (from its working tree), then the `default` row (this checkout's
    pointer on the default stream; on a parallel stream the base branch's pointer, from
    `execution.base_branch`, else the local copy), then one row per other in-flight phase, read
    from its worktree's files while that worktree is on disk (workspace v67: uncommitted progress
    included), then its branch, then `origin/<branch>`, else the local copy -- labelled so. Git is touched
    only when a stamped phase is in flight (the same gate as `current_stream`); with none, this is
    a single working-tree default row and no git call is made. The Host branch column is nested only.
    """
    nested = NESTED is not None
    stream = state.get("stream")
    own = next((p for p in phases if stream and (phase_execution(p) or {}).get("branch") == stream), None)
    others = [p for p in phases if phase_in_flight(p) and p is not own]
    use_git = bool((own or others) and _git_available())
    rows = []

    base_dir = str(HOST_ROOT or ROOT)

    def where(worktree):  # the default homes sit under the checkout's root: print them relative to it, keeping the tracked file free of home paths
        if worktree and os.path.isabs(worktree) and os.path.commonpath([base_dir, worktree]) == base_dir:
            return os.path.relpath(worktree, base_dir)
        return worktree

    def add(stream_cell, phase_id, status, cur, done, host, worktree, source, facts=None):
        worktree = where(worktree)
        waits = f"{facts['waits']}{' (stale)' if facts['stale'] else ''}" if facts else "-"
        cells = [f"`{clean_cell(stream_cell)}`", f"`{clean_cell(phase_id)}`" if phase_id else "-", clean_cell(status) or "-",
                 f"`{clean_cell(cur)}`" if cur else "-", done or "-", waits]
        if nested:
            cells.append("detached" if host is HOST_DETACHED else f"`{clean_cell(host)}`" if host else "-")
        cells += [f"`{clean_cell(worktree)}`" if worktree else "-", clean_cell(source)]
        rows.append("| " + " | ".join(cells) + " |")

    if own is not None:
        execution = phase_execution(own)
        cur, done = _phase_progress(own, own["slices"])
        short = _parallel_verdict_pair(own["id"], own.get("status"), (own.get("review") or {}).get("status"), own["slices"],
                                       None, False, True)[0]
        facts = {"waits": parallel_waits(own, own["slices"]), "source": "working tree",
                 "stale": parallel_stale(own["slices"], ROOT / own["path"])}
        add(stream, own["id"], short, cur, done, _host_branch_cell(execution), execution.get("worktree"), "working tree", facts)

    # The default row.
    if own is None:
        pid, cur_slice = state.get("current_phase"), state.get("current_slice")
        phase = next((p for p in phases if p["id"] == pid), None)
        if phase is None:
            add("default", None, "idle", None, None, None, None, "working tree")
        else:
            _, done = _phase_progress(phase, phase["slices"])
            add("default", pid, phase.get("status"), cur_slice or "none", done, None, None, "working tree")
    else:
        base = (phase_execution(own) or {}).get("base_branch")
        plist, source = None, "local copy"
        if base and use_git:
            plist = _phases_at_ref(base)
            if plist is not None:
                source = f"branch {base}"
        sel = stream_phases(plist if plist is not None else phases, None)
        pid = resolve_current(sel)[0]  # the default stream's pointer, as its own rebuild picks it
        target = next((q for q in sel if q.get("id") == pid), None)
        if target is None:
            add("default", None, "idle", None, None, None, None, source)
        else:
            if plist is not None:
                target["slices"] = _slices_at_ref(base, target["id"]) or []
                if live is not None:
                    live[target["id"]] = (target, target["slices"], f"branch `{clean_cell(base)}`")
            cur_slice = resolve_current([target])[1]
            _, done = _phase_progress(target, target["slices"])
            add("default", target["id"], target.get("status"), cur_slice or "none", done, None, None, source)

    linked = cloud_linked()
    for p in others:
        execution = phase_execution(p)
        branch = execution.get("branch")
        # A linked checkout's copy of a leased phase is what sikstack holds (the begin step's pull), so it is the
        # truth when the phase's worktree is not on this disk; its branch stands still at the lease's start.
        data, slices, source = p, p["slices"], "sikstack" if linked else "local copy"
        branch_gone, merged, pdir = False, None, None
        on_disk = _phase_at_worktree(execution["worktree"], p["id"]) if use_git and isinstance(execution.get("worktree"), str) else None
        if on_disk is not None:
            data, slices = on_disk
            pdir = Path(execution["worktree"]) / _repo_prefix() / "works" / "phases" / "active" / p["id"]
            tip = _rev_parse(branch) if branch else None
            source = tip[:7] if tip and not _worktree_phase_moved(execution["worktree"], p["id"]) else "worktree"
            if live is not None:
                live[p["id"]] = (data, slices, f"its worktree `{clean_cell(where(execution['worktree']))}`")
        if use_git and branch:
            for candidate in ((branch, f"origin/{branch}") if on_disk is None and not linked else ()):
                found = _phase_json_at_ref(candidate, p["id"])
                if found is not None:
                    data, slices = found, _slices_at_ref(candidate, p["id"]) or []
                    source = (_rev_parse(candidate) or candidate)[:7]
                    if live is not None:
                        live[p["id"]] = (data, slices, f"branch `{clean_cell(candidate)}`")
                    break
            branch_gone = not _branch_exists(branch)
            if not branch_gone:
                merged = _git(["merge-base", "--is-ancestor", branch, "HEAD"], check=False).returncode == 0
        short = _parallel_verdict_pair(p["id"], data.get("status"), (data.get("review") or {}).get("status"), slices,
                                       merged, branch_gone, False)[0]
        cur, done = _phase_progress(data, slices)
        facts = {"waits": parallel_waits(data, slices), "source": source, "stale": parallel_stale(slices, pdir)}
        PARALLEL_FACTS[p["id"]] = facts
        add(branch or "-", p["id"], short, cur, done, _host_branch_cell(execution), execution.get("worktree"),
            f"`{source}`" if source not in ("worktree", "sikstack", "local copy") else source, facts)

    head = (["Stream", "Phase", "Status", "Current slice", "Done", "Waits on"] + (["Host branch"] if nested else [])
            + ["Worktree", "Source"])
    return ["## Streams", "", "| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + rows + [""]


def rebuild_backlog(phases: list, state: dict, index: dict) -> None:
    lines = [
        "# Backlog", "", "> Generated dashboard. Do not put detailed task context here; edit phase/slice/agenda folders instead.",
        "> Status box: `[x]` done · `[~]` pending — waiting on operator · `[r]` ready — plan approved, awaiting execution · `[ ]` open/in progress.", "",
        "## Pointer", "",
        f"- Current phase: `{state.get('current_phase') or 'none'}`",
        f"- Current slice: `{state.get('current_slice') or 'none'}`",
        f"- Next slice: `{state.get('next_slice') or 'none'}`",
        f"- Waiting on operator: `{state.get('waiting_on_operator') or 'none'}`",
    ]
    if state.get("stream"):  # only in a parallel-phase checkout; absent on the default stream
        lines.append(f"- Stream: `{clean_cell(state['stream'])}` (parallel phase checkout; the pointer above is scoped to it)")
    live = {}  # phase id -> (phase data, slices, where) for every phase streams_section read from elsewhere
    version = backlog_version_line()
    lines += [
        f"- Proposed agendas: `{(index.get('agenda_counts') or {}).get('proposed', 0)}`",
        f"- Open agendas: `{sum((index.get('agenda_counts') or {}).get(key, 0) for key in ('open', 'in_progress'))}`",
        f"- sikstack version: `{'unknown' if version is None else version}`", "",
        *streams_section(phases, state, live),
        "## Active Phases", "", "| Phase | Status | Review | Name | Current Slice | Path |", "|---|---|---|---|---|---|",
    ]
    if not phases:
        lines.append("| - | - | - | - | - | - |")
    for p in phases:
        data, slices, _ = live.get(p["id"], (p, p["slices"], None))
        current = next((s["id"] for s in selectable_slices(data, slices)), "none")
        name = clean_cell(p.get("name", ""))
        review = clean_cell((data.get("review") or {}).get("status"))
        current_cell = f"`{current}`"
        execution = phase_execution(p)
        if execution:  # runs on its own branch; read from it when git could reach it, else this checkout's copy
            current_cell += f" · parallel: `{clean_cell(execution.get('branch'))}`"
        elif phase_pinned(p):  # v42's legacy pin; since v43 the default stream needs no marker
            current_cell += " · pinned: default stream"
        lines.append(f"| [{status_box(data.get('status'))}] `{p['id']}` | `{data.get('status')}` | `{review}` | {name} | {current_cell} | `{p['path']}` |")
    for p in phases:
        data, slices, read_from = live.get(p["id"], (p, p["slices"], None))
        lines.extend(["", f"## Phase {p['id']}: {p['name']}", ""])
        if read_from:  # its slices advance elsewhere: show them as that worktree or branch records them
            lines.extend([f"_Read live from {read_from}, where this phase advances._", ""])
        lines.extend(["| Slice | Status | Name | Kind | Path |", "|---|---|---|---|---|"])
        rows = []
        for s in slices:
            checkbox = status_box(s.get("status"))
            name = clean_cell(s.get("name", ""))
            if s.get("status") == "dropped" and s.get("outcome"):  # why it ended without landing (its --note)
                name += f" (dropped: {clean_cell(s.get('outcome'))})"
            path = s.get("path") or f"{p['path']}/slices/{s['id']}"  # slice.json read at a ref carries no path
            rows.append(f"| [{checkbox}] `{s['id']}` | `{s['status']}` | {name} | `{clean_cell(s.get('kind', ''))}` | `{path}` |")
        lines.extend(rows)
    lines.append("")
    write_text(WORKS / "backlog.md", "\n".join(lines))  # .sikstack/works/backlog.md: the rendered view
