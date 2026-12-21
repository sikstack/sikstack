"""Templates, `phase new`, `slice new`, slice deps, slice status, start and finish."""
from __future__ import annotations

import re

from wf_store import NESTED, NESTED_HOST_BRANCH_ARG, PLUGIN_ROOT, shown, WORKFLOW_CMD, WORKTREE_HINT_TAIL
from wf_model import (
    ACTIVE, full_slice_id, nested_repos, now_iso, _one_line, PHASE_ID_RE, PHASE_MD_BUDGET, read_json, SLICE_KINDS,
    slice_closed, SLICE_STATUSES, SLICE_STOP_KINDS, WORKS,
)
from wf_stamp import write_json, write_text
from wf_ids import (
    all_active_phases, append_event, archived_phase_ids, head_commit, _id_token, id_token_refusal, mint_phase_id,
    phase_dirs, phase_execution, slice_dirs,
)
from wf_gitio import _rev_parse
from wf_select import (
    _active_phase, BARRIER_KINDS, current_stream, declared_dependencies, declared_slice_lines, DEPENDS_DECLARED,
    new_acceptance, _order_of, phase_acceptance, start_warning, stream_phases,
)
from wf_notebook import (
    notebook_report, notebook_section_line, notebook_sections_hint, notebook_step, parallel_plan_lines, phase_md_size,
    undeclared_middle_slices,
)
from wf_streams import STATUS_AT
from wf_section import rebuild_index_and_state


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_pr": (
        'new_pr_block',
    ),
    "wf_repo_base": (
        '_phase_repo_path', '_repo_current_branch',
    ),
    "wf_agenda_cmds": (
        'agenda_require_item',
    ),
    "wf_cloud": (
        'cloud_linked',
    ),
    "wf_cloud_boundary": (
        'cloud_finish_commit_record', 'COMMITTED_AT',
    ),
}


def require_phase(phase_id: str) -> Path:
    p = ACTIVE / phase_id
    if not (p / "phase.json").exists():
        raise SystemExit(f"phase not found: {phase_id}")
    return p


def require_slice(slice_id: str) -> Path:
    phase_id = slice_id.split(".", 1)[0]
    s = ACTIVE / phase_id / "slices" / slice_id
    if not (s / "slice.json").exists():
        raise SystemExit(f"slice not found: {slice_id}")
    return s


def load_template(name: str) -> str:
    """A phase seed: the workspace's own `works/templates/<name>` when it keeps one (an operator's edit, a
    migrated install), else the plugin's `templates/works/<name>`, which updates with the plugin."""
    own = WORKS / "templates" / name
    return (own if own.is_file() else PLUGIN_ROOT / "templates" / "works" / name).read_text(encoding="utf-8")


def render_template(text: str, **values: str) -> str:
    for k, v in values.items():
        text = text.replace(f"__{k.upper()}__", v)
    return text


def phase_md_template() -> str:
    """The phase-notebook seed (`load_template`; the plugin always ships one)."""
    return load_template("phase.md")


def create_slice(phase_id: str, slice_id: str, name: str, kind: str, order, risk: str, source: dict, depends_on=None, declared=False) -> Path:
    require_phase(phase_id)
    if not slice_id.startswith(f"{phase_id}."):
        raise SystemExit(f"slice id must start with {phase_id}.")
    sdir = ACTIVE / phase_id / "slices" / slice_id
    if sdir.exists():
        raise SystemExit(f"slice already exists: {slice_id}")
    created = now_iso()
    data = {
        "id": slice_id, "phase_id": phase_id, "name": name, "kind": kind, "status": "todo", "order": order,
        "depends_on": depends_on or [], **({DEPENDS_DECLARED: True} if declared else {}), "created_at": created, "started_at": None, "completed_at": None, "risk": risk, "source": source,
        "paths": {"plan": "plan.md", "result": "result.md"},
        "outcome": None,  # one line, set by `slice finish --outcome`; rendered in the phase's ## Slices table
        "validation": {"required": [], "last_run": None, "last_status": "pending"},
        "archive": {"archived": False, "archived_at": None, "archive_path": None},
    }
    write_json(sdir / "slice.json", data)
    # Neither context file is scaffolded: the orchestrator writes its free-form native
    # plan to plan.md at the slice's turn, and the executor writes its free-form
    # result.md at slice end — a fresh slice folder holds only slice.json.
    return sdir


def _with_host_anchors(data: dict, anchors: dict) -> dict:
    """`data` with `anchors` merged into its `host_anchors` block, the block placed right after
    `acceptance` (or appended) when it is new, so phase.json keeps reading naturally."""
    current = data.get("host_anchors")
    merged = dict(current) if isinstance(current, dict) else {}
    merged.update(anchors)
    if "host_anchors" in data:
        data["host_anchors"] = merged
        return data
    ordered = {}
    for key, value in data.items():
        ordered[key] = value
        if key == "acceptance":
            ordered["host_anchors"] = merged
    ordered.setdefault("host_anchors", merged)
    data.clear()
    data.update(ordered)
    return data


def _with_repo_anchors(data: dict, entries: dict) -> dict:
    """`data` with `entries` ({repo name: anchor entry}) merged into its `repo_anchors` block (P40,
    multi-repo only), the block placed right after `host_anchors` (else `acceptance`, else appended)
    when it is new -- `_with_host_anchors`' ordering idiom."""
    current = data.get("repo_anchors")
    merged = dict(current) if isinstance(current, dict) else {}
    merged.update(entries)
    if "repo_anchors" in data:
        data["repo_anchors"] = merged
        return data
    after = "host_anchors" if "host_anchors" in data else "acceptance"
    ordered = {}
    for key, value in data.items():
        ordered[key] = value
        if key == after:
            ordered["repo_anchors"] = merged
    ordered.setdefault("repo_anchors", merged)
    data.clear()
    data.update(ordered)
    return data


def explicit_phase_id(phase_id: str) -> str:
    """An explicit `phase new --phase` id, checked before anything is written: any of the three shapes
    (`P46-k2` with a valid tail -- its number need not be the next one --, an old `P12`, or a v73 `P-` token),
    never one that exists active or archived (an archived id is spent), and a v73 token only as v73's mint
    would have drawn it (`id_token_refusal`). SystemExit otherwise."""
    if not PHASE_ID_RE.fullmatch(phase_id):
        raise SystemExit(f"phase must look like P46-k2 (a number and a two-symbol tail with a letter), P12 or P-7kq2"
                         f" (got {phase_id!r}); omit --phase and the engine mints one")
    if (ACTIVE / phase_id).exists():
        raise SystemExit(f"phase already exists: {phase_id}")
    if phase_id in archived_phase_ids():
        raise SystemExit(f"phase already exists (archived): {phase_id}; an archived id is spent -- omit --phase and the engine mints one")
    token = _id_token(phase_id)
    reason = id_token_refusal(token) if token else None
    if reason:
        raise SystemExit(f"phase id {phase_id} refused: {reason}; omit --phase and the engine mints one")
    return phase_id


def new_phase(args: argparse.Namespace) -> None:
    agenda = getattr(args, "agenda", None)
    if agenda is not None:
        agenda_require_item(agenda)  # P66: refused before an id is minted or anything is written
    raw = getattr(args, "phase", None)
    phase_id = mint_phase_id() if raw is None else explicit_phase_id(raw)
    pdir = ACTIVE / phase_id
    order = _clean_order(args.order) if args.order is not None else max([read_json(p / "phase.json").get("order", 0) for p in phase_dirs()], default=0) + 1
    phase_data = {
        "id": phase_id, "name": args.name, "objective": args.objective, "status": "planned", "order": order,
        "created_at": now_iso(), "started_at": None, "completed_at": None,
        "review": {"status": "pending", "reviewed_at": None, "reviewer": None, "note": None},
        "acceptance": new_acceptance(),
        "pr": new_pr_block(),  # P51: the phase's PR branches (pr branch / pr record); the pass guard reads it
        "pass_record": 2,  # P125: its pass, gate open and pre-pass pr record need topics/review-record.json (wf_record: R0, R1)
        "paths": {"phase_md": "phase.md", "intent_md": "intent.md", "slices_dir": "slices"},
        "archive": {"archived": False, "archived_at": None, "archive_path": None},
    }
    if NESTED is not None:
        # The nested repo never sees the host's commits, so phase scope's base is the host HEAD now
        # (null while the host has no commit). At root this key is never written.
        phase_data = _with_host_anchors(phase_data, {"created": head_commit() or None})
    repo_stamp_lines = []
    repos = nested_repos()
    if repos:
        # P40 multi-repo: each registered repo's own range starts at its HEAD now (null while it has
        # no commit); `branch` lets phase scope note a repo later switched to another branch.
        stamped = {}
        for repo in repos:
            rpath, why = _phase_repo_path(repo, phase_data)
            if rpath is None:
                repo_stamp_lines.append(f"repo_anchors: {repo['name']} not stamped ({why}) -- phase scope reports it 'no anchor'")
                continue
            head = _rev_parse("HEAD", cwd=rpath)
            stamped[repo["name"]] = {"created": head, "branch": _repo_current_branch(rpath), "review_pass": None, "review_base": None}
        if stamped:
            phase_data = _with_repo_anchors(phase_data, stamped)
            repo_stamp_lines.insert(0, "repo_anchors=" + ", ".join(
                f"{n}@{(e['created'] or 'none')[:7]} ({e['branch'] or 'detached'})" for n, e in stamped.items()) + " -- phase scope's base per repo")
    if agenda is not None:
        phase_data["agenda"] = agenda  # P66 D4: present only while linked
    write_json(pdir / "phase.json", phase_data)
    # Seed the notebook from the template: fixed sections plus an empty generated ## Slices
    # block, which the rebuild at the end of this function fills immediately.
    write_text(pdir / "phase.md", render_template(phase_md_template(), PHASE_ID=phase_id, NAME=args.name, OBJECTIVE=args.objective))
    write_text(pdir / "intent.md", render_template(load_template("intent.md"), PHASE_ID=phase_id, CAPTURED_AT=now_iso(), ORIGIN="operator"))
    create_slice(phase_id, f"{phase_id}.DECOMP", "decompose phase", "decomposition", 0, "high", source={"type": "new_phase", "id": phase_id})
    create_slice(phase_id, f"{phase_id}.REVIEW", "phase review", "review", 9999, "high", source={"type": "new_phase", "id": phase_id})
    append_event("phase_created", phase=phase_id, **({"agenda": agenda} if agenda is not None else {}))
    rebuild_index_and_state()
    print(f"created phase {phase_id}: {shown(pdir)}")
    if agenda is not None:
        print(f"linked {phase_id} to {agenda}")
    for line in repo_stamp_lines:
        print(line)
    # Creation stamps nothing: a phase starts its worktree at its first run (the default since
    # 0.36.0), and `next` names that `worktree start` while the phase is planned.
    if getattr(args, "on_main", False):
        print(f"note: --on-main is a no-op since v43 -- the default stream IS the default, so {phase_id} already runs here; nothing was stamped")
    # A phase created while another one is mid-flight can start beside it at once.
    # In a nested install (P35) the command also names the phase's host branch.
    busy = next((p for p in all_active_phases() if p["id"] != phase_id and p.get("status") == "in_progress" and phase_execution(p) is None), None)
    if busy:
        print(f"hint: {busy['id']} is in progress -- this phase can run in parallel on its own branch: {WORKFLOW_CMD} worktree start {phase_id}{NESTED_HOST_BRANCH_ARG}{WORKTREE_HINT_TAIL}")


def _clean_order(value):
    """Normalize an explicit order: whole numbers stay ints, fractions stay floats so a
    slice/phase can be inserted between two neighbors (e.g. --order 4.5 sorts between 4 and 5)."""
    return int(value) if float(value).is_integer() else float(value)


def _auto_order(pdir: Path, explicit):
    if explicit is not None:
        return _clean_order(explicit)
    orders = [read_json(s / "slice.json").get("order", 0) for s in slice_dirs(pdir) if read_json(s / "slice.json").get("kind") != "review"]
    return max(orders, default=0) + 10


def new_slice(args: argparse.Namespace) -> None:
    pdir = require_phase(args.phase)
    args.slice = full_slice_id(args.phase, args.slice)  # v73: a bare suffix (S1) names a slice of --phase
    order = _auto_order(pdir, args.order)
    deps = declared_dependencies(args.phase, args.slice, order, args.depends_on)  # None: undeclared, as before
    source = {"type": "manual", "id": None}
    if getattr(args, "cut_by", None):  # P158: the review that cut this fix slice, provenance only (nothing reads it to decide)
        rid = full_slice_id(args.phase, args.cut_by)
        rjson = pdir / "slices" / rid / "slice.json"
        if not rjson.is_file() or read_json(rjson).get("kind") != "review":
            raise SystemExit(f"slice new {args.slice}: --cut-by {args.cut_by} is not a review slice of {args.phase}; nothing was written")
        source = {"type": "review", "id": rid}
    sdir = create_slice(args.phase, args.slice, args.name, args.kind, order, args.risk, source=source, depends_on=deps or [], declared=deps is not None)
    append_event("slice_created", phase=args.phase, slice=args.slice)
    rebuild_index_and_state()
    print(f"created slice {args.slice}: {shown(sdir)}")
    if args.kind not in SLICE_KINDS:
        print(f"advice: kind {args.kind} is not one of {', '.join(sorted(SLICE_KINDS))}; it routes on the high row")
    for line in declared_slice_lines(args.kind, deps, args.slice):
        print(line)


def set_slice_deps(args: argparse.Namespace) -> None:
    """Declare an existing slice (v77): write its `depends_on` and the declared marker, under the same rules
    as `slice new --depends-on`. Refused for a barrier kind (it runs alone); a `done` slice gets advice and nothing is written (no effect)."""
    sdir = require_slice(args.slice)
    data = read_json(sdir / "slice.json")
    phase_id = sdir.parents[1].name
    if data.get("kind") in BARRIER_KINDS:
        raise SystemExit(f"slice deps {args.slice}: kind {data.get('kind')} is a barrier that runs alone; refused, nothing was written")
    if slice_closed(data):
        print(f"advice: slice deps {args.slice}: the slice is {data.get('status')}, so a declaration has no effect; nothing was written")
        return
    deps = declared_dependencies(phase_id, args.slice, _order_of(data), args.depends_on)
    if data.get(DEPENDS_DECLARED) is True and (data.get("depends_on") or []) == deps:
        print(f"unchanged {args.slice}")
    else:
        data["depends_on"], data[DEPENDS_DECLARED] = deps, True
        write_json(sdir / "slice.json", data)
        append_event("slice_declared", slice=args.slice, depends_on=deps)
        rebuild_index_and_state()
        print(f"declared {args.slice}")
    for line in declared_slice_lines(data.get("kind"), deps, args.slice):
        print(line)


def cmd_parallel_plan(args: argparse.Namespace) -> None:
    """`phase rounds`: what the engine lets run together in a phase (v77): its open slices in rounds, the
    undeclared middle slices (each runs alone).
    Read-only: the decomposition runs it before it returns, and slice finish prints the same plan."""
    pdir = require_phase(args.phase)
    phase = _active_phase(pdir.name) or {}
    lines = parallel_plan_lines(phase)
    if not lines:
        print(f"parallel_plan={pdir.name}: no open slice")
        return
    for line in lines:
        print(line)
    loose = undeclared_middle_slices(phase)
    if loose:
        print(f"undeclared={', '.join(str(s.get('id')) for s in loose)} (advice: each runs alone until it is declared: "
              f"{WORKFLOW_CMD} slice deps <slice> --depends-on <id>|none)")


def _set_slice_status(sdir: Path, status: str, pending=None) -> str:
    """Write the status; `pending` (a {kind, on_words, since} record) is stored only with status `pending`.
    Leaving `pending` clears the record; a bare `pending` keeps one only when the slice was already pending."""
    data = read_json(sdir / "slice.json")
    old = data.get("status")
    data["status"] = status
    data[STATUS_AT] = now_iso()  # every change, a resume included: a copy read from a branch or sikstack is judged by it
    if status == "pending" and pending is not None:
        data["pending"] = pending
    elif status != "pending" or old != "pending":
        data.pop("pending", None)
    if status == "in_progress" and not data.get("started_at"):
        data["started_at"] = now_iso()
    if status == "done":
        data["completed_at"] = now_iso()
    else:  # a linked checkout's commit record (COMMITTED_AT) holds only while the slice stays done
        data.pop(COMMITTED_AT, None)
    write_json(sdir / "slice.json", data)
    return old


def set_slice_status(slice_id: str, status: str, pending=None) -> None:
    if status not in SLICE_STATUSES:
        raise SystemExit(f"invalid slice status: {status}")
    sdir = require_slice(slice_id)
    old = _set_slice_status(sdir, status, pending)
    extra = {"stop_kind": pending["kind"]} if pending else {}
    append_event("slice_status_changed", slice=slice_id, old_status=old, new_status=status, **extra)
    rebuild_index_and_state()


def cmd_set_slice_status(args: argparse.Namespace) -> None:
    """slice status: a `pending` stop is typed with --stop-kind and --on-words, both, and only with `pending`;
    a `pending` without them is refused, nothing written (the invariant: a pending stop halts the run).
    `dropped` (0.66) ends a slice that will not land, and needs --note (why, and what was or was not applied),
    stored as its `outcome` and rendered in `## Slices`; --note goes with `dropped` only."""
    stop_kind, on_words = getattr(args, "stop_kind", None), getattr(args, "on_words", None)
    on_words = _one_line(on_words) if on_words is not None else None
    note = _one_line(getattr(args, "note", None) or "").strip()
    if (args.status == "dropped") != bool(note):
        raise SystemExit(f"slice status {args.slice} {args.status}: refused, nothing written -- " + (
            "a dropped slice needs --note \"<why it ends without landing; what was or was not applied>\""
            if args.status == "dropped" else "--note goes with dropped only"))
    pending = None
    if args.status != "pending":
        if stop_kind or on_words is not None:
            raise SystemExit(f"slice status: --stop-kind/--on-words type a pending stop; refused with status {args.status!r}")
    else:
        if not stop_kind or not on_words:
            raise SystemExit(f"slice status {args.slice} pending: refused, nothing written -- a pending stop needs both "
                             f"--stop-kind <{'|'.join(SLICE_STOP_KINDS)}> and --on-words \"<what the operator's words will do>\"")
        pending = {"kind": stop_kind, "on_words": on_words, "since": now_iso()}
    if note:  # checked first, so an unknown id or a refused status writes nothing; stored before the status's rebuild
        sdir = require_slice(args.slice)
        data = read_json(sdir / "slice.json")
        data["outcome"] = note
        write_json(sdir / "slice.json", data)
    set_slice_status(args.slice, args.status, pending)
    print(f"slice {args.slice}: {args.status}" + (f" (stop_kind={stop_kind})" if pending else ""))


def _start_phase_with_slice(sdir: Path) -> None:
    """0.20.0: a slice start is the phase's start. A `planned` phase moves to `in_progress` and stamps `started_at`
    once (`_set_phase_status` keeps an earlier stamp); any other status is left alone, so a start never moves a phase
    backward (review, pending, blocked, done) and a reopened phase keeps what `phase reopen` set. Written before the
    slice's own status so its one rebuild renders both."""
    pdir = sdir.parents[1]  # .../<phase>/slices/<slice> -> <phase>
    if read_json(pdir / "phase.json").get("status") != "planned":
        return
    old = _set_phase_status(pdir, "in_progress")
    append_event("phase_status_changed", phase=pdir.name, old_status=old, new_status="in_progress", by="slice start")


def linked_default_start_refusal(slice_id: str):
    """0.23.0, a linked checkout's default stream: the one line refusing the slice start that would start a second
    phase there, or None. Every default checkout of a linked project shares one pointer (works/state.json is the
    project's), so a phase started beside one already in flight would have each machine's `next` follow the other's
    phase; a second phase runs in its own leased checkout instead (worktree start, which needs it still planned). Read
    before anything is written. Local mode keeps its rule (each clone has its own pointer), and so do a worktree
    phase's own checkout and a phase that is not planned (already started, or reopened)."""
    if not cloud_linked():
        return None
    pdir = require_slice(slice_id).parents[1]  # .../<phase>/slices/<slice> -> <phase>
    data = read_json(pdir / "phase.json")
    execution = phase_execution(data)
    if data.get("status") != "planned" or (execution and execution.get("branch")):
        return None
    phases = all_active_phases()
    if current_stream(phases) is not None:
        return None
    flying = [p for p in stream_phases(phases, None) if p.get("id") != data.get("id") and p.get("status") not in ("planned", "done")]
    if not flying:
        return None
    other = flying[0]
    pid = data.get("id") or pdir.name
    return (f"slice start {slice_id} refused: phase {other['id']} is {other.get('status')} on this checkout's default "
            f"stream, which every default checkout of this linked project shares (one pointer), so {pid} would run "
            f"beside it and each machine's next would follow the other's phase; run {pid} in its own checkout: "
            f"{WORKFLOW_CMD} worktree start {pid} (nothing was written)")


def start_slice(args: argparse.Namespace) -> None:
    refusal = linked_default_start_refusal(args.slice)
    if refusal:
        raise SystemExit(refusal)
    warning = start_warning(args.slice)  # P42.F1: declared phases only; read before the start changes the state
    _start_phase_with_slice(require_slice(args.slice))
    set_slice_status(args.slice, "in_progress")
    print(f"started {args.slice}")
    if warning:
        print(warning)
    step = notebook_step(args.slice.split(".", 1)[0])  # §6: a warning, never a refusal
    if step:
        todo = ("advice: run the notebook_move lines `next` prints before dispatching" if step["form"] == "moves"
                else "advisory: nothing left to move (`next` names what remains)")
        print(f"warning: notebook {step['phase']} is over budget ({step['bytes']} of {PHASE_MD_BUDGET} B) -- {todo}")


def finish_slice(args: argparse.Namespace) -> None:
    sdir = require_slice(args.slice)
    pdir = sdir.parents[1]  # .../<phase>/slices/<slice> -> <phase>
    decomposition = read_json(sdir / "slice.json").get("kind") == "decomposition"
    loose = []
    if decomposition:  # v77: the cut decides parallelism; an undeclared slice runs alone
        loose = undeclared_middle_slices(_active_phase(pdir.name) or {})
    outcome = (getattr(args, "outcome", None) or "").strip()
    if outcome:  # stored before the status change, so the rebuild it triggers renders the row
        data = read_json(sdir / "slice.json")
        data["outcome"] = outcome
        write_json(sdir / "slice.json", data)
    set_slice_status(args.slice, "done")
    if not outcome:  # a warning, never an error: the slice is still finished
        print(f"warning: no --outcome recorded for {args.slice}; the ## Slices row will be blank")
    print(f"finished {args.slice}")
    recorded = cloud_finish_commit_record(args.slice)  # a linked checkout with nothing uncommitted: no commit waits
    if recorded:
        print(recorded)
    if decomposition:  # v77: the engine's determination of what runs together, for the orchestrator to relay
        for line in parallel_plan_lines(_active_phase(pdir.name) or {}):
            print(line)
    for s in loose:
        print(f"advice: {s.get('id')} is a middle slice left undeclared, so it runs alone: "
              f"{WORKFLOW_CMD} slice deps {s.get('id')} --depends-on <an earlier slice of this phase>|none")
    if decomposition:  # 0.24.0: what DECOMP's end declares, named while it can still redirect the run
        for line in decomposition_end_lines(pdir):
            print(line)
    lines_n, bytes_n = phase_md_size(sdir.parents[1])  # .../<phase>/slices/<slice> -> <phase>
    if lines_n or bytes_n:  # the notebook is where the next slice reads its state; keep it in view
        over = " \u2014 OVER BUDGET" if bytes_n > PHASE_MD_BUDGET else ""  # bytes judge; lines are informational
        print(f"phase.md: {lines_n} lines / {bytes_n} bytes (budget {PHASE_MD_BUDGET} bytes){over}")
        if bytes_n > PHASE_MD_BUDGET:
            print(f"  {notebook_sections_hint(sdir.parents[1])}")
        report = notebook_report(pdir.name, (pdir / "phase.md").read_text(encoding="utf-8"))
        for section in report["flagged"]:  # a section over its own budget or holding long entries
            print(f"  {notebook_section_line(section)}")


# intent.md's `Branches:` label line (create-phase writes it), after list, quote, bold and table markup; a value of
# none or n/a names no branch.
BRANCHES_LINE_RE = re.compile(r"^[\s>*_|-]*branches[*_\s]*[:=|][*_\s]*(.*)$", re.IGNORECASE | re.MULTILINE)


def decomposition_end_lines(pdir: Path) -> list:
    """slice finish's advice on a decomposition (0.24.0): the acceptance gate still undeclared, and an intent.md
    `Branches:` line while the phase's pr block records no branch and no waiver. Read-only; a legacy phase (no gate
    block, no pr block) gets neither line."""
    data = read_json(pdir / "phase.json")
    lines = []
    acceptance = phase_acceptance(data)
    if acceptance is not None and acceptance.get("required") is None:
        lines.append(f"advice: the acceptance gate is undeclared: {WORKFLOW_CMD} gate {pdir.name} require | waive --note \"why\"")
    block = data.get("pr")
    try:
        intent = (pdir / "intent.md").read_text(encoding="utf-8")
    except OSError:
        intent = ""
    named = [m.group(1).strip(" *_|`") for m in BRANCHES_LINE_RE.finditer(intent)]
    named = [v for v in named if v and v.lower().rstrip(".") not in ("none", "n/a", "-")]
    if named and isinstance(block, dict) and not block.get("branches") and not block.get("waived"):
        lines.append(f"advice: intent.md names Branches: but no PR branch is recorded: {WORKFLOW_CMD} pr branch {pdir.name} --name <b>")
    return lines


def _set_phase_status(pdir: Path, status: str) -> str:
    data = read_json(pdir / "phase.json")
    old = data.get("status")
    data["status"] = status
    if status == "in_progress" and not data.get("started_at"):
        data["started_at"] = now_iso()
    if status == "done":
        data["completed_at"] = now_iso()
    write_json(pdir / "phase.json", data)
    return old
