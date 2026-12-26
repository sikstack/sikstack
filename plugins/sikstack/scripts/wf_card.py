"""The resume card and its lines, the one-line usage errors, phase blockers, archive, `cmd_check` and `rotate_backlog`."""
from __future__ import annotations

import shutil
import sys

from wf_store import NESTED, NESTED_PROBLEMS, ROOT, shown, WORKFLOW_CMD
from wf_model import ACTIVE, ARCHIVED, now_iso, _one_line, PHASE_MD_BUDGET, read_json, slice_closed, slugify, timestamp
from wf_stamp import engine_mutation, engine_stale, write_json
from wf_ids import all_active_phases, append_event, phase_dirs, phase_execution, slice_dirs
from wf_gitio import _branch_exists, _git, _git_available
from wf_select import (
    acceptance_gate_is_open, current_stream, goes_on_beside, phase_acceptance, phase_declared, ready_set, resolve_current,
    _slice_ids, slice_declared, STOP_STATUSES, stream_phases, wave_held,
)
from wf_notebook import notebook_step
from wf_section import rebuild_index_and_state
from wf_validate import validate
from wf_phases import require_phase
from wf_review import _left_to_close_holds, no_product_file


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_pr": (
        '_pr_label', 'phase_pr',
    ),
    "wf_pr_record": (
        'pr_lines',
    ),
    "wf_pr_sync": (
        '_pr_open_entries', '_pr_open_hint', 'pr_open_items',
    ),
    "wf_close": (
        'pr_stack_items',
    ),
    "wf_cold": (
        'archived_base_dirs', 'linked',
    ),
    "wf_task": (
        'task_card_line',
    ),
    "wf_retire": (
        'phase_retire_archive',
    ),
}


RESUME_CARD_FIELD = 160    # a free-text field (a span description, the operator's words) is cut to this


def _card_cut(text, limit: int = RESUME_CARD_FIELD) -> str:
    text = _one_line(text or "")
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."



def wave_card_lines(phase: dict, sid) -> list:
    """The resume card's wave lines for a declared phase, none otherwise: a sibling's stop that the pointer's
    lines do not show, then one `wave:` line -- the running wave slices, those of them whose result.md exists
    (returned), the ready set and the stops -- with the wave's next action. A barrier is never running or
    returned there, and while one holds the phase alone the card has no `wave:` line (P42.F1)."""
    if not phase_declared(phase):
        return []
    wave, lines = ready_set(phase), []
    shown_stop = phase.get("status") in STOP_STATUSES or any(s["id"] == sid for s in wave["stops"])
    hidden = None if shown_stop else next(iter(wave["stops"]), None)
    if hidden is not None:
        hid, record = hidden["id"], hidden.get("pending")
        if hidden.get("status") == "blocked":
            lines.append(f"stop: slice {hid} blocked -- report the blocker (its result.md) to the operator")
        elif isinstance(record, dict):
            lines.append(f"stop: slice {hid} {record.get('kind')} (since {record.get('since')}) -- the operator's words will: "
                         f"{_card_cut(record.get('on_words'))}; they clear it with slice status {hid} in_progress")
        else:
            lines.append(f"stop: slice {hid} untyped pending -- say what you need; the operator's words clear it with slice status {hid} in_progress")
    if wave_held(wave):
        return lines
    returned = [s for s in wave["running"] if (ACTIVE / phase["id"] / "slices" / s["id"] / "result.md").is_file()]
    stops = ([phase["id"]] if phase.get("status") in STOP_STATUSES else []) + [s["id"] for s in wave["stops"]]
    if wave["design"]:
        then = f"start the ready ones: the design stop of {_slice_ids(wave['design'])} holds only what builds on it, and every barrier"
    else:
        designs = any(s.get("kind") == "co-work" and slice_declared(s) and not slice_closed(s) for s in phase["slices"])
        then = "start nothing new: a stop is on disk" if stops else (
            "start the ready set only while no stop" + (" but a declared design's" if designs else "") + " is on disk")
    lines.append(f"wave: running={_slice_ids(wave['running'])}; returned={_slice_ids(returned)}; ready={_slice_ids(wave['ready'])}; "
                 f"stops={','.join(stops) or 'none'} -- in a /do-whole-phase run, wait for every running span (never re-dispatch one), "
                 f"finish each returned slice, and {then}")
    return lines


def pr_open_card_line(phases: list):
    """The resume card's one compact `pr_open:` line (the first open PR and `+N more`), or None."""
    items = pr_open_items(phases)
    if not items:
        return None
    pid, ph, e = items[0]
    more = f" +{len(items) - 1} more (`next` lists them)" if len(items) > 1 else ""
    return f"pr_open: {pid} {_pr_label(e)} state={e.get('state') or 'unsynced'} ({_pr_open_hint(pid, ph, e, short=True)}){more}"


def pr_stack_card_line(phases: list):
    """The resume card's compact `pr_stack:` line (the first stacked PR needing action and `+N more`), or None."""
    items = pr_stack_items(phases)
    if not items:
        return None
    pid, e, base, lower, _steps = items[0]
    more = f" +{len(items) - 1} more" if len(items) > 1 else ""
    return f"pr_stack: {pid} {_pr_label(e)} base={base} lower={lower}{more} (`next` prints the steps)"


# The resume card (P37, v61): computed from state at print time, never stored; `next --card` prints it. After a
# compaction the Claude Code adapter's SessionStart hook prints the same card with the running spans it reads
# from the session (`spans`); the engine itself never reads a transcript. The card names files, never their
# contents, and is at most RESUME_CARD_MAX bytes.
RESUME_CARD_MAX = 2048
RESUME_CARD_SPANS = 4      # running spans listed by name; the rest are `+N more`


def review_line(phase, sdata, spans):
    """The next action for a `todo`/`ready` fix slice while a review of its phase is `in_progress`, else None
    (read-only; `next --card` and `next` print it alike).

    The review cuts fix slices and never dispatches them: with its span running, wait; with none (or spans unknown,
    as in `next`), the round is the orchestrator's, every todo fix slice alike. The line names review-phase's
    rounds.md sections (*After the hand-back*, *A lost review*) and restates none of their steps: those are the skill's."""
    if not phase or not sdata or sdata.get("kind") != "fix" or sdata.get("status") not in ("todo", "ready"):
        return None
    rid = next((s["id"] for s in phase.get("slices") or [] if s.get("kind") == "review" and s.get("status") == "in_progress"), None)
    if rid is None:
        return None
    if spans:
        return f"{rid} is in_progress and an executor is running (see spans): wait for its notification, never dispatch a fix slice or re-dispatch"
    yours = (f"the round is yours, by review-phase's rounds.md: *After the hand-back* if {rid} returned (the todo fix "
             f"slices {rid}'s result.md's fixes names), *A lost review* if it did not")
    if spans is None:
        return f"if {rid}'s span still runs, wait for its notification; else {yours}"
    return f"{rid} is in_progress and no span runs: {yours}"


def _card_next_action(sid: str, sdata: dict, sdir: Path, spans, phase=None) -> str:
    """The slice's next action, derived from its status and which of plan.md / result.md exist."""
    status = sdata.get("status")
    if status == "blocked":
        return "blocked: report the blocker (result.md) to the operator; nothing advances until it clears"
    action = review_line(phase, sdata, spans) or _plain_next_action(sid, sdata, sdir, spans)
    if (phase and status == "in_progress" and sdata.get("kind") == "co-work" and slice_declared(sdata)
            and ready_set(phase)["running"]):
        action += "; it goes on beside the running wave slices, never waiting for them"  # the operator answered meanwhile
    return action


def _plain_next_action(sid: str, sdata: dict, sdir: Path, spans) -> str:
    status, kind = sdata.get("status"), sdata.get("kind")
    start = f"slice start {sid}, then " if status in ("todo", "ready") else ""
    if (sdir / "result.md").is_file():
        return f"read result.md's verdict head, then slice finish {sid} --outcome \"<its summary>\", check, commit"
    if not (sdir / "plan.md").is_file():
        return f"{start}plan it: write plan.md" + ("" if kind == "co-work" else f" and pin its route (the adapter's `route {sid}`) as its ## Dispatch")
    if kind == "co-work":
        return f"{start}continue the design-cowork loop inline from the round on disk; a running span below is its drafter or critic -- wait for it"
    if spans:
        return "an executor is running (see spans): wait for its notification, never re-dispatch"
    if spans is None:
        return (f"{start}dispatch from plan.md's ## Dispatch -- unless an executor dispatched before the compaction "
                "is still running: then wait for its notification, never re-dispatch")
    return f"{start}dispatch from plan.md's ## Dispatch (the prompt's first line: slice: {sid})"


def resume_card(spans=None, read_spans: bool = False) -> str:
    """The resume card: the pointer, the next action (or the typed stop), the open gates, the slice's file
    paths and, when the caller read them (`read_spans`: the adapter's hook), the running spans (None: no
    session found) -- computed from state now, read-only, at most RESUME_CARD_MAX bytes."""
    phases = all_active_phases()
    stream = current_stream(phases)
    phase_id, sid, _next = resolve_current(stream_phases(phases, stream))
    lines = [f"resume card (computed from state; files are named, not quoted; commands run as `{WORKFLOW_CMD} <command>`)"]
    if stream:
        lines.append(f"stream={stream}")
    try:  # P52: a done phase's open PR (the close, a team's merge, an archive hold); never the network
        pr_open = pr_open_card_line(phases)
    except Exception:  # noqa: BLE001 - the card always prints
        pr_open = None
    try:  # P52: a stacked PR needing a merge and a retarget; never the network
        pr_stack = pr_stack_card_line(phases)
    except Exception:  # noqa: BLE001 - the card always prints
        pr_stack = None
    try:  # 0.17.0: the open tasks, so a compacted session knows one is in flight
        tasks = task_card_line()
    except Exception:  # noqa: BLE001 - the card always prints
        tasks = None
    if not phase_id:
        lines.append("pointer: no active phase")
        if tasks:
            lines.append(tasks)
        lines.append("next action: create a phase (/create-phase), from an agenda or a new request"
                     + ("; or finish the open task" if tasks else ""))
        if pr_open:
            lines.append(pr_open)
        if pr_stack:
            lines.append(pr_stack)
        return _card_fit(lines)
    phase = next(p for p in phases if p["id"] == phase_id)
    pdir = ACTIVE / phase_id
    sdata = next((s for s in phase["slices"] if s.get("id") == sid), None) if sid else None
    sdir = ACTIVE / phase_id / "slices" / sid if sid else None
    pointer = f"pointer: phase {phase_id} {phase.get('status')}"
    if sdata:
        pointer += f"; slice {sid} {sdata.get('status')} ({sdata.get('kind') or '?'}/{sdata.get('risk') or '?'})"
    lines.append(pointer)
    if tasks:
        lines.append(tasks)
    acceptance = phase_acceptance(phase)
    gate_open = acceptance_gate_is_open(phase)
    record = sdata.get("pending") if sdata and sdata.get("status") == "pending" else None
    if gate_open:
        lines.append(f"stop: phase {phase_id} acceptance gate open -- relay the walkthrough (`gate {phase_id}` prints it); "
                     f"the operator's words clear it with gate {phase_id} clear --words \"<their words>\"")
    elif phase.get("status") == "pending":
        lines.append(f"stop: phase {phase_id} pending -- report what you need; the operator's words clear it with phase status {phase_id} in_progress")
    elif phase.get("status") == "blocked":
        lines.append(f"stop: phase {phase_id} blocked -- report the blocker to the operator")
    elif sdata and sdata.get("status") == "pending":
        if isinstance(record, dict):
            lines.append(f"stop: {record.get('kind')} (since {record.get('since')}) -- the operator's words will: {_card_cut(record.get('on_words'))}")
        else:
            lines.append("stop: untyped pending -- say what you need and what the operator's words will do")
        go_on = "the design's report goes to the operator, then go on with the wave below" if goes_on_beside(ready_set(phase)) else "wait for the operator"
        lines.append(f"next action: {go_on}; their words clear it with slice status {sid} in_progress")
    elif sdata:
        lines.append(f"next action: {_card_next_action(sid, sdata, sdir, spans, phase)}")
    else:
        lines.append("next action: no open slice -- review or archive the phase")
    lines.extend(wave_card_lines(phase, sid))  # P42: declared phases only
    gates = []
    if acceptance is None:
        gates.append("acceptance=legacy (no gate)")
    else:
        required = acceptance.get("required")
        state = ("open" if gate_open else "cleared" if acceptance.get("cleared_at") else "not opened") if required is True else None
        gates.append(f"acceptance={'required, ' + state if required is True else 'waived' if required is False else 'UNDECLARED'}")
    execution = phase_execution(phase)
    if execution:
        gates.append(f"parallel={execution.get('branch')} (merge only past worktree gate {phase_id})")
    lines.append("gates: " + "; ".join(gates))
    if pr_open:
        lines.append(pr_open)
    if pr_stack:
        lines.append(pr_stack)
    pr = pr_lines(phase)  # P51: silent for a phase without a pr block or with no branch recorded
    if pr:
        lines.append("pr: " + "; ".join(ln.replace("pr_branch=", "", 1) for ln in pr))
    step = notebook_step(phase_id) if phase.get("status") != "done" else None  # §6: silent under budget
    if step:
        lines.append(f"notebook: over budget ({step['bytes']}/{PHASE_MD_BUDGET} B) -- "
                     + ("run the notebook_move lines `next` prints before the next dispatch" if step["form"] == "moves"
                        else "advisory: nothing left to move (`next` names what remains)"))
        notebook_at = len(lines) - 1
    else:
        notebook_at = None
    if read_spans and spans is None:
        lines.append("running spans: unknown (no session transcript found)")
    elif read_spans and not spans:
        lines.append("running spans: none")
    elif read_spans:
        shown_spans = [_card_cut(s, 80) for s in spans[:RESUME_CARD_SPANS]]
        more = f" +{len(spans) - RESUME_CARD_SPANS} more" if len(spans) > RESUME_CARD_SPANS else ""
        lines.append("running spans: " + "; ".join(shown_spans) + more)
    if sdir is not None:
        result = sdir / "result.md"
        lines.append(f"plan: {shown(sdir / 'plan.md')}" + ("" if (sdir / "plan.md").is_file() else " (not yet)"))
        lines.append(f"result: {shown(result) if result.is_file() else 'not yet'}")
    lines.append(f"phase: {shown(pdir / 'phase.md')}")
    lines.append(f"intent: {shown(pdir / 'intent.md')}")
    if notebook_at is not None and len("\n".join(lines).encode("utf-8")) > RESUME_CARD_MAX:
        del lines[notebook_at]  # optional: it yields before the card's own lines are cut
    return _card_fit(lines)


def _card_fit(lines: list) -> str:
    """Join the card and hold it to RESUME_CARD_MAX bytes (UTF-8): a card over the cap loses its tail."""
    text = "\n".join(lines)
    data = text.encode("utf-8")
    if len(data) <= RESUME_CARD_MAX:
        return text
    return data[: RESUME_CARD_MAX - 4].decode("utf-8", "ignore").rstrip() + "\n..."


ONE_LINE_USAGE_COMMANDS = set()  # filled by _one_line_usage_errors as main() registers each agenda parser


def _one_line_usage_errors(parser: argparse.ArgumentParser) -> None:
    """A usage error on this subcommand prints one line (`<prog> <command>: error: <message>`, exit 2), never
    the usage block: the agenda's refusals are each exactly one line, the web's "Change refused" text. Two
    paths raise one: an error inside the subparser (a missing argument, a bad value) calls this parser's
    `error`, replaced here; an unknown option or an extra positional is left over and raised by the top-level
    parser's `parse_args`, so the command is recorded in ONE_LINE_USAGE_COMMANDS and main() gives the
    top-level parser the same one-line `error` for a run of that command only."""
    ONE_LINE_USAGE_COMMANDS.add(parser.prog.rsplit(" ", 1)[-1])
    parser.error = lambda message: parser.exit(2, f"{parser.prog}: error: {message}\n")


def _phase_blocker_kinds(pdir: Path) -> list:
    """Reasons a phase is not cleanly archivable, typed: `[(kind, text)]`, kind one of "slices",
    "review", "pr" (P52: a recorded PR not yet merged) or "set" (P130-3g: its own worktree set, leased to a linked checkout
    or not; only `phase archive <P>` retires it). Empty list means ready. `_phase_blockers` is this list's text.
    A retired `consolidation` field from an older install never holds a phase."""
    phase = read_json(pdir / "phase.json")
    slices = [read_json(s / "slice.json") for s in slice_dirs(pdir)]
    reasons = []
    not_done = [s["id"] for s in slices if not slice_closed(s)]  # a dropped slice is closed
    if not_done:
        reasons.append(("slices", f"unfinished slices: {', '.join(not_done)}"))
    review_status = phase.get("review", {}).get("status")
    if review_status != "pass":
        reasons.append(("review", f"review is {review_status!r}, not pass"))
    # One "left to close" definition shared with `review --verdict pass` (`wf_review._left_to_close_holds`):
    # unmerged PRs (opened or recorded with no URL yet), unrecorded product files in scope, and any live worktree set.
    for kind, text in _left_to_close_holds(phase["id"], phase):
        reasons.append((kind, _phase_set_text(phase) if kind == "set" else text))
    return reasons


def _phase_set_text(phase: dict) -> str:
    """Why a phase with its own worktree set stays active, and the one command that retires it."""
    holder, pid = _phase_lease_holder(phase), phase["id"]
    if holder:
        return (f"leased to checkout {holder}, its worktree phase's own checkout; phase archive {pid} retires it from that "
                "checkout's parent or from inside the set (its close releases it too)")
    how = f"phase archive {pid} retires it" if NESTED is not None else f"worktree teardown {pid} retires it (at root)"
    return f"it has its own worktree set ({phase_execution(phase).get('branch')}); {how}"


def _phase_lease_holder(phase: dict):
    """The checkout a linked workspace's phase is leased to (execution.lease.checkout), or None."""
    lease = (phase_execution(phase) or {}).get("lease")
    holder = lease.get("checkout") if isinstance(lease, dict) else None
    return holder if isinstance(holder, str) and holder else None


def _phase_blockers(pdir: Path) -> list:
    """Reasons a phase is not cleanly archivable; empty list means ready."""
    return [text for _, text in _phase_blocker_kinds(pdir)]


# "Close it as it stands": `phase archive <P> --force --words` ends an unfinished phase on the operator's words. The block
# is written on the archived phase.json alone: {at, words, not_done: [line], branches: [{repo, branch, url}]}. It is no
# pass and no accept: `status`, `review` and the gate stay as they were. `phase restore` moves it into its event.
AS_IT_STANDS = "closed_as_it_stands"


def _slice_records(pdir: Path) -> list:
    """[(folder name, slice.json's data, or None when it is missing or cannot be read)] of each slice folder, in order."""
    found, top = [], pdir / "slices"
    for sdir in top.iterdir() if top.is_dir() else []:
        if sdir.is_dir():
            try:
                data = read_json(sdir / "slice.json")
            except (OSError, ValueError):
                data = None
            found.append((sdir.name, data if isinstance(data, dict) else None))
    order = lambda data: data["order"] if data and isinstance(data.get("order"), (int, float)) else 999999  # noqa: E731
    return sorted(found, key=lambda row: (order(row[1]), row[0]))


def _require_closing_words(args: argparse.Namespace) -> None:
    """Refuse `--words` where it cannot stand for the operator's word to end one phase, before anything is written."""
    why = None
    if args.all_phases:
        why = "--words ends one phase, by its id, never --all"
    elif not args.force:
        why = "--words ends a phase as it stands and goes with --force; a phase that is done is archived without either"
    elif not args.words.strip():
        why = "--words needs the operator's literal words: ending a phase as it stands is their decision"
    else:
        try:
            args.words.encode("utf-8")
        except UnicodeEncodeError:
            why = "--words is not UTF-8 text, so it cannot be recorded as they wrote it"
    if why:
        raise SystemExit(f"phase archive: refused -- {why} -- nothing was written")


def as_it_stands(pdir: Path, words: str, set_branches=None) -> dict:
    """The AS_IT_STANDS block of the phase folder `pdir`, read before anything is removed or written: the words as given,
    what was not done, and each branch that may hold its unmerged work (its recorded PR branches not read as merged, and
    those of its worktree set with commits). What cannot be read is a line of its own, never left out. `set_branches`:
    wf_retire.set_branches; None for a phase with no worktree set."""
    phase = read_json(pdir / "phase.json")
    left = []
    for name, data in _slice_records(pdir):
        if data is None:
            left.append(f"slice {name}: its slice.json could not be read")
        elif not slice_closed(data):
            left.append(f"slice {data.get('id') or name} ({_one_line(str(data.get('name') or ''))}): {data.get('status')}")
    review = phase.get("review")
    if not isinstance(review, dict):
        left.append("review: its record could not be read")
    elif review.get("status") != "pass":
        left.append(f"review: {review.get('status')}, not passed")
    gate = phase_acceptance(phase)
    if gate is None and "acceptance" in phase:
        left.append("acceptance gate: its record could not be read")
    elif gate is not None and gate.get("required") is None:
        left.append("acceptance gate: never declared")
    elif gate is not None and gate["required"] and not gate.get("cleared_at"):
        left.append("acceptance gate: required, not cleared")

    block, rows = phase_pr(phase), []
    recorded = block["branches"] if block else []
    waived = bool(block and block.get("waived"))
    if block is None and "pr" in phase:
        left.append("pull requests: the record of its branches could not be read")
    in_set = {(row["repo"], row["branch"]): row for row in set_branches or []}
    for entry in recorded:
        if entry.get("state") == "merged":
            continue
        own, url = in_set.get((entry.get("repo"), entry.get("branch"))), entry.get("url")
        if url:
            left.append(f"PR {_pr_label(entry)} ({url}): " + (
                f"{entry['state']}, not merged, when last read {entry.get('synced_at')}" if entry.get("state")
                else "never read since it was recorded, so not known to be merged"))
        elif not waived:
            left.append(f"branch {_pr_label(entry)}: no PR opened")
        if url or not (own and own["dropped"]):
            rows.append({"repo": entry.get("repo"), "branch": entry.get("branch"), "url": url or None})
    known = {(entry.get("repo"), entry.get("branch")) for entry in recorded}
    for key, row in in_set.items():
        if key in known or row["ahead"] == 0:
            continue
        rows.append({"repo": row["repo"], "branch": row["branch"], "url": None})
        if not waived:
            held = "commits that could not be counted" if row["ahead"] is None else f"{row['ahead']} commit(s)"
            left.append(f"branch {_pr_label(row)}: {held}, no PR recorded")
    if set_branches is None and not recorded and not waived and not (block is None and "pr" in phase):
        free, why = no_product_file(phase["id"], phase)
        if not free:
            left.append(f"product files, no branch recorded for them: {why}")
    return {"at": now_iso(), "words": words, "not_done": left, "branches": rows}


def as_it_stands_lines(phase_id: str, block: dict) -> list:
    """What `phase archive --words` prints of the block it stored. The guard reads active phases alone, so an archived one,
    its review passed or not, refuses nothing (another active phase that recorded the branch still may)."""
    lines = ["closed as it stands, in the operator's words:", *(f"  {line}" for line in block["words"].splitlines())]
    lines += [f"not done ({len(block['not_done'])}):", *(f"  - {line}" for line in block["not_done"])] if block["not_done"] else [
        "not done: nothing found open in its record"]
    named = ", ".join(f"{_pr_label(row)} ({row['url'] or 'no PR opened'})" for row in block["branches"])
    lines.append(f"left as it is: {named}" if named else "left as it is: no branch of its work is recorded, so none can be named")
    lines.append("not held: with the phase archived, nothing of it refuses a push, a pull request, Ready or a merge of this work; each "
                 f"still needs the operator's word; {WORKFLOW_CMD} phase restore {phase_id} brings the phase back, with any hold of its own")
    lines.append("no pass was recorded and no gate cleared; nothing was pushed, marked Ready, merged or closed")
    code = sys.stdout.encoding or "utf-8"  # their words never stop the command on a terminal that cannot show them
    return [line.encode(code, "backslashreplace").decode(code) for line in lines]


def _parallel_branch_merged(execution: dict, git_ok: bool = None) -> bool:
    """True when a parallel phase's branch is merged into HEAD. No branch, a deleted branch (merged
    and torn down) and a workspace without git all count as merged; otherwise the branch must be an
    ancestor of HEAD. The one test `worktree merge-finish` and `phase rotate` share."""
    git_ok = _git_available() if git_ok is None else git_ok
    branch = execution.get("branch")
    if git_ok and branch and _branch_exists(branch):
        return _git(["merge-base", "--is-ancestor", branch, "HEAD"], check=False).returncode == 0
    return True


def _archive_one(pdir: Path, forced: bool, retired=None, stands=None) -> Path:
    """Move a single phase folder to archived/, writing its manifest (with `retired`, what the retire of its worktree set
    kept: wf_retire) and, with `stands`, the AS_IT_STANDS block. No rebuild."""
    phase = read_json(pdir / "phase.json")
    phase_id = phase["id"]
    review_status = phase["review"].get("status") if isinstance(phase.get("review"), dict) else None
    # an engine older than the block restores a phase with it still on: that archive's words are never this one's
    earlier = phase.pop(AS_IT_STANDS, None)
    base_name = f"{timestamp()}_{phase_id}_{slugify(phase.get('name', phase_id))}"
    archive_name = base_name
    suffix = 1
    held = set(archived_base_dirs())  # a linked checkout's evicted archive folders: their names are taken too
    while (ARCHIVED / archive_name).exists() or archive_name in held:
        suffix += 1
        archive_name = f"{base_name}_{suffix}"
    dest = ARCHIVED / archive_name
    manifest = {
        "phase_id": phase_id, "archived_at": now_iso(),
        "archive_reason": "forced" if forced else "phase_review_passed",
        "review_verdict": review_status,
        "source_path": str(pdir.relative_to(ROOT)), "archive_path": str(dest.relative_to(ROOT)),
        "slices": [(data or {}).get("id") or name for name, data in _slice_records(pdir)],
    }
    if retired is not None:
        manifest["retired"] = retired
    if stands is not None:
        phase[AS_IT_STANDS] = stands
    if stands is not None or earlier is not None:
        write_json(pdir / "phase.json", phase)
    write_json(pdir / "archive_manifest.json", manifest)
    engine_mutation(dest)
    shutil.move(str(pdir), str(dest))
    append_event("phase_archived", phase=phase_id, archive_path=str(dest.relative_to(ROOT)), **({"retired": True} if retired else {}),
                 **({f"earlier_{AS_IT_STANDS}": earlier} if earlier is not None else {}))
    return dest


def archived_line(phase_id: str, dest: Path) -> str:
    """Where an archived phase now is. Linked, sikstack: the commit step takes the folder off this disk (cold), so no
    local path is named (P130-3g); `cold fetch` copies it into the cache to read."""
    if linked():
        return (f"sikstack holds it at {dest.relative_to(ROOT).as_posix()}/, off this disk once this command lands (a "
                f"linked checkout keeps archived phases in sikstack only); to read it here: {WORKFLOW_CMD} cold fetch {phase_id}")
    return shown(dest)


def cmd_phase_archive(args: argparse.Namespace) -> None:
    """`phase archive <P>`: one review-passed phase. `--all`: every active phase, only once every one is done
    (`phase rotate` is the partial sweep). `--force` is for exceptional cleanup of an unfinished phase only; with
    `--words`, the operator's literal words, it ends the phase as it stands (as_it_stands).
    P130-3g: a phase with its own worktree set is retired first (wf_retire.phase_retire_archive); `--all` never moves one."""
    if bool(args.all_phases) == bool(args.phase):
        raise SystemExit("phase archive: name one phase, or --all for every active phase")
    if args.words is not None:
        _require_closing_words(args)
    pdirs = phase_dirs() if args.all_phases else [require_phase(args.phase)]
    if not pdirs:
        print("no active phases to archive")
        return
    if not args.all_phases and phase_execution(read_json(pdirs[0] / "phase.json")):
        phase_retire_archive(args, pdirs[0])
        return
    sets = [read_json(pdir / "phase.json") for pdir in pdirs]
    sets = [phase for phase in sets if phase_execution(phase)]
    if sets:  # 0.14.0 a leased phase, P130-3g any set: --force or not, only phase archive <P> moves it, after its retire
        raise SystemExit("phase archive --all refused: " + "; ".join(f"phase {phase['id']}: {_phase_set_text(phase)}" for phase in sets)
                         + " (nothing was written)")
    held = [(pdir, _phase_blocker_kinds(pdir)) for pdir in pdirs] if not args.force else []
    if args.all_phases:
        advice = []
        blockers = [(pdir, [text for _, text in kinds]) for pdir, kinds in held if kinds]
    else:
        advice = [f"advice: {read_json(pdir / 'phase.json')['id']}: {text}; archived anyway, so next no longer lists it"
                  for pdir, kinds in held for kind, text in kinds if kind == "pr"]
        blockers = [(pdir, [text for kind, text in kinds if kind != "pr"]) for pdir, kinds in held]
        blockers = [(pdir, reasons) for pdir, reasons in blockers if reasons]
    if blockers and not args.all_phases:
        raise SystemExit(f"phase {args.phase} is not archivable ({'; '.join(blockers[0][1])}). Finish/review it, or use --force for exceptional cleanup.")
    if blockers:
        print("not archiving: every active phase must be done (the last review slice complete) with nothing left to close before a batch archive.")
        for pdir, reasons in blockers:
            print(f"- {read_json(pdir / 'phase.json')['id']}: {'; '.join(reasons)}")
        raise SystemExit("Finish or close the active phases first, or use --force for exceptional cleanup.")
    stands = as_it_stands(pdirs[0], args.words) if args.words is not None else None
    archived = [(read_json(pdir / "phase.json")["id"], _archive_one(pdir, forced=args.force, stands=stands)) for pdir in pdirs]
    rebuild_index_and_state()
    for line in advice:
        print(line)
    if not args.all_phases:
        print(f"archived phase {args.phase}: {archived_line(args.phase, archived[0][1])}")
        for line in as_it_stands_lines(args.phase, stands) if stands else []:
            print(line)
        return
    print(f"archived {len(archived)} phase(s):")
    for phase_id, dest in archived:
        print(f"- {phase_id}: {archived_line(phase_id, dest)}")


def cmd_check(args: argparse.Namespace) -> None:
    """`check`: rebuild the generated files, then validate (exit 1 on an invalid record); `--no-rebuild`
    validates only. A malformed nested marker is never rebuilt on: check validates and lists it."""
    if not args.no_rebuild and not (NESTED is not None and NESTED_PROBLEMS):
        rebuild_index_and_state()
        if not engine_stale():  # an older engine than the stamp rebuilt nothing (its warning line says so)
            print("rebuilt workflow")
    code = validate()
    if getattr(args, "record", None):
        code = _check_record(args.record) or code
    sys.exit(code)


def _check_record(phase: str) -> int:
    """`check --record <P>`: the pass-record rules a pass and `gate open` run, read here without moving anything."""
    from wf_pr_record import pass_record_refusals  # late: wf_pr_record reaches back into the card's modules
    pdir = require_phase(phase)
    refusals = pass_record_refusals(read_json(pdir / "phase.json")["id"], read_json(pdir / "phase.json"), "pass")
    if refusals is None:
        print(f"record: not applicable to {phase} (a legacy phase, or no product file in phase scope)")
        return 0
    if not refusals:
        print(f"record: holds for {phase} (R0-R1)")
        return 0
    print(f"record: {len(refusals)} rule(s) broken for {phase}:\n" + "\n".join(f"  {r}" for r in refusals))
    return 1


def _rotate_sweep(include_open_prs: bool = False) -> None:
    """The archive sweep: archive every phase that is cleanly archivable right now (every slice done,
    review `pass`, no unmerged PR, no worktree set of its own) and leave the rest active, then rebuild. Whole phases, never
    forced, phase archive's manifest -- the partial sweep phase archive --all cannot do, since phase archive --all
    refuses unless EVERY active phase is done. Its output is `--archive-only`'s, verbatim. `include_open_prs` (P130-3g,
    `--include-open-prs`): a phase whose only holds are open PRs (each last synced as draft or ready; a closed-unmerged or
    never-synced one still holds) is archived too, with phase archive <P>'s advice line per PR."""
    pdirs = phase_dirs()
    if not pdirs:
        print("no active phases to rotate")
        return
    ready, blocked, sets, advice = [], [], [], []
    for pdir in pdirs:
        phase = read_json(pdir / "phase.json")
        phase_id = phase["id"]
        kinds = _phase_blocker_kinds(pdir)
        open_prs = _pr_open_entries(phase)
        if (include_open_prs and kinds and all(kind == "pr" for kind, _ in kinds)  # every hold a PR open on GitHub, as last synced
                and len(open_prs) == len(kinds)
                and all(entry.get("state") in ("draft", "ready") for entry in open_prs)):
            advice += [f"advice: {phase_id}: {text}; archived anyway, so next no longer lists it" for _, text in kinds]
            kinds = []
        (blocked if kinds else ready).append((phase_id, pdir))
        sets += [f"- {phase_id}: {text}" for kind, text in kinds if kind == "set"]  # P130-3g: the line names phase archive <P>
    if not ready:
        rebuild_index_and_state()
        print(f"no done phases to rotate; {len(blocked)} phase(s) still active: {', '.join(p for p, _ in blocked)}")
        for line in sets:
            print(line)
        return
    archived = []
    for phase_id, pdir in ready:
        dest = _archive_one(pdir, forced=False)
        archived.append((phase_id, dest))
    rebuild_index_and_state()
    for line in advice:
        print(line)
    print(f"rotated {len(archived)} done phase(s) to archived:")
    for phase_id, dest in archived:
        print(f"- {phase_id}: {archived_line(phase_id, dest)}")
    if blocked:
        print(f"left {len(blocked)} phase(s) active: {', '.join(p for p, _ in blocked)}")
    for line in sets:
        print(line)


def rotate_backlog(args: argparse.Namespace) -> None:
    """The step of /rotate-backlog: `rotate=refused` on a parallel stream (writes nothing, exits non-zero),
    else `rotate=archive` and the sweep (`_rotate_sweep`). `--archive-only` is the sweep alone, with no
    rotate= line. Either takes `--include-open-prs` (P130-3g)."""
    include = bool(getattr(args, "include_open_prs", False))
    if getattr(args, "archive_only", False):
        _rotate_sweep(include)
        return
    stream = current_stream(all_active_phases())
    if stream is not None:
        print(f"rotate=refused stream={stream}")
        raise SystemExit("phase rotate wrote nothing: archiving runs on the default stream only -- run it from the main checkout, not this phase's worktree")
    print("rotate=archive")
    _rotate_sweep(include)
