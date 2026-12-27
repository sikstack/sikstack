"""`cmd_next`: this checkout's pointer."""
from __future__ import annotations

from wf_store import shown, WORKFLOW_CMD, WORKFLOW_COMMITS_NONE
from wf_model import ACTIVE, _one_line, read_json, WORKS
from wf_ids import phase_in_flight
from wf_select import acceptance_gate_is_open, _active_phase, goes_on_beside, phase_acceptance, ready_set, wave_lines
from wf_notebook import notebook_step_lines
from wf_streams import parallel_facts_suffix
from wf_section import rebuild_index_and_state
from wf_phases import require_slice
from wf_card import resume_card, review_line


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_merge": (
        'merge_ready_line', 'parallel_start_hint',
    ),
    "wf_pr_check": (
        'nested_next_lines',
    ),
    "wf_pr_record": (
        '_pr_next_lines',
    ),
    "wf_pr_sync": (
        'pr_open_lines',
    ),
    "wf_close": (
        'pr_stack_lines',
    ),
    "wf_task": (
        'task_next_lines',
    ),
    "wf_cloud_boundary": (
        'cloud_commits_waiting_line', 'cloud_feedback_line', 'cloud_store_line',
    ),
    "wf_cloud": (
        'cloud_linked',
    ),
}


def cmd_next(args: argparse.Namespace) -> None:
    """Print this checkout's pointer. When the current phase is not done and its notebook is over
    PHASE_MD_BUDGET, `notebook_over_budget=` (and up to 3 `notebook_move=` commands, the moves form;
    none, the advisory form) follows the pointer and wave lines, and in the WAITING block precedes its
    `After the operator approves` line: run the moves before the next dispatch. Silent under budget."""
    rebuild_index_and_state()
    if getattr(args, "card", False):  # the resume card alone (the adapter's hook adds the running spans)
        print(resume_card())
        return
    state = read_json(WORKS / "state.json")
    # Nested install: name the host, and hold the first product commit until the operator has
    # confirmed the host's commit convention. Printed before every return below; silent at root.
    for line in nested_next_lines():
        print(line)
    if cloud_linked():  # cloud mode: sikstack's revisions are the history, so no workflow-repo commit
        print(cloud_store_line())
        print(WORKFLOW_COMMITS_NONE)
        print(cloud_commits_waiting_line())  # the waiting-commit record git gives in local mode
        feedback = cloud_feedback_line()  # the head answer's untriaged count (0.22.0): found without asking
        if feedback:
            print(feedback)
    # Stream context. Both lines are silent on the default stream with no parallel
    # phases, so an untouched workspace sees exactly the output it saw before.
    stream = state.get("stream")
    if stream:
        print(f"stream={stream} (parallel phase checkout; the pointer below is scoped to this phase)")
    index = read_json(WORKS / "index.json")
    elsewhere = [
        f"{p['id']}:{p['execution'].get('branch')}{parallel_facts_suffix(p['id'])}"  # the id:branch prefix is grepped: keep it
        for p in index.get("active_phases", [])
        if phase_in_flight(p) and p["execution"].get("branch") != stream
    ]
    if elsewhere:
        print(f"parallel_phases_elsewhere={', '.join(elsewhere)} (not in this stream; each runs from its own branch)")
    ready = merge_ready_line(stream, index.get("active_phases", []))
    if ready:
        print(ready)
    try:  # P52: every done phase's open PR, before every return below; read from the record, never the network
        for line in pr_open_lines(index):
            print(line)
    except Exception as exc:  # noqa: BLE001 - the pointer must print whatever a phase's pr block holds
        print(f"pr_open=unreadable error={_one_line(str(exc)) or type(exc).__name__}")
    try:  # P52: a stacked PR whose lower PR merged, vanished or moved; local refs only, never the network
        for line in pr_stack_lines(index):
            print(line)
    except Exception as exc:  # noqa: BLE001 - the pointer must print whatever a phase's pr block holds
        print(f"pr_stack=unreadable error={_one_line(str(exc)) or type(exc).__name__}")
    for line in task_next_lines():  # 0.17.0: one open_task= per open task; a task never moves the pointer below
        print(line)
    waiting = state.get("waiting_on_operator")
    if waiting:
        kind = "slice" if "." in waiting else "phase"
        clear = f"slice status {waiting} in_progress" if kind == "slice" else f"phase status {waiting} in_progress"
        # An open acceptance gate is the same `pending` halt with a concrete script attached:
        # print the walkthrough, and clear through gate clear so cleared_at and the words get stamped.
        gate = None
        if kind == "phase" and (ACTIVE / waiting / "phase.json").exists():
            pdata = read_json(ACTIVE / waiting / "phase.json")
            if acceptance_gate_is_open(pdata):
                gate = phase_acceptance(pdata)
                clear = f"gate {waiting} clear --words \"<the operator's words>\""
        print(f"current_phase={state.get('current_phase')}")
        for line in _pr_next_lines(state.get("current_phase")):  # P51: silent for a phase without a pr block
            print(line)
        print(f"waiting_on_operator={waiting}")
        phase = _active_phase(state.get("current_phase"))
        beside = phase is not None and goes_on_beside(ready_set(phase))  # a declared design's stop, with work beside it
        print(f"WAITING ON OPERATOR: {kind} {waiting} is pending [~] -- operator co-work needed (validation or an operator-run action) "
              + ("-- a design stop that holds only what builds on it: its report goes to the operator, then go on with the "
                 "slices listed below" if beside else "-- stop: start, finish or advance nothing until the operator's words clear it"))
        if kind == "slice":
            try:
                record = read_json(require_slice(waiting) / "slice.json").get("pending")
            except (OSError, ValueError, SystemExit):
                record = None
            if isinstance(record, dict):
                print(f"stop_kind={record.get('kind')}")
                print(f"on_words={_one_line(record.get('on_words') or '')}")
            else:
                print("stop_kind=untyped (set it with --stop-kind/--on-words)")
        print("Do not finish it, or start a slice not listed in ready_slices=, before the operator's words." if beside else
              "Do not start, finish, or advance past it. Report what you need, then wait for the operator.")
        for line in wave_lines(phase):  # P42: declared phases only
            print(line)
        if gate:
            print(f"acceptance_gate=open (requested_at={gate.get('requested_at')}) -- the operator must walk what the phase made before this phase's review can pass "
                  f"-- relay the walkthrough; it clears with gate {waiting} clear --words \"<their words>\", never phase status")
            print("WALKTHROUGH:")
            print(gate.get("walkthrough") or "(none recorded)")
        for line in notebook_step_lines(waiting.split(".", 1)[0]):  # §6: a notebook write, not an advance
            print(line)
        print(f"After the operator approves, clear it: {WORKFLOW_CMD} {clear}")
        if gate:
            print("Add --note \"...\" to record what the operator reported.")
        return
    current_slice = state.get("current_slice")
    if not current_slice:
        if state.get("current_phase"):
            print(f"current_phase={state['current_phase']}")
            for line in _pr_next_lines(state["current_phase"]):
                print(line)
            print("no open slice in the current phase; review/archive it or create a new phase")
        else:
            print("no active slice; create a phase (from an agenda or a new request)")
        return
    sdir = require_slice(current_slice)
    print(f"current_phase={current_slice.split('.', 1)[0]}")
    for line in _pr_next_lines(current_slice.split(".", 1)[0]):
        print(line)
    print(f"current_slice={current_slice}")
    print(f"slice_path={shown(sdir)}")
    print(f"next_slice={state.get('next_slice') or 'none'}")
    phase = _active_phase(state.get("current_phase"))
    cur = next((s for s in (phase or {}).get("slices") or [] if s.get("id") == current_slice), None)
    line = review_line(phase, cur, None)  # P158: a fix slice beside a running review, the card's line (spans unknown)
    if line:
        print(f"next_action={line}")
    for line in wave_lines(phase):  # P42: declared phases only
        print(line)
    for line in notebook_step_lines(current_slice.split(".", 1)[0]):  # §6: silent under budget
        print(line)
    hint = parallel_start_hint(state, index)
    if hint:
        print(hint)
