"""`validate`: every check `sikstack check` runs on the workspace."""
from __future__ import annotations

import re
import subprocess

from wf_store import (
    _converted_from_problems, HOST_ANCHOR_KEYS, HOST_ROOT, NESTED, NESTED_KEYS, NESTED_MARKER, NESTED_NOTE_KEYS,
    NESTED_OPTIONAL_KEYS, NESTED_PROBLEMS, NESTED_SCHEMA, ROOT, shown,
)
from wf_model import (
    ACTIVE, ARCHIVED, EXECUTION_MODES, HELD_MARKER, nested_repos, PHASE_ID_RE, PHASE_MD_BUDGET, PHASE_MD_TARGET,
    PHASE_STATUSES, PINNED_MODE, read_json, RETIRED_STOP_KINDS, slice_closed, SLICE_KINDS, SLICE_STATUSES,
    SLICE_STOP_KINDS, WORKS,
)
from wf_ids import all_active_phases, archived_phase_ids, _nested_execution_problems, _nested_execution_repo_problems
from wf_select import declaration_checks
from wf_notebook import dangling_pointers, notebook_report, notebook_section_line, notebook_sections_hint, phase_md_size
from wf_caps import READ
from wf_host_block import PROBLEMS as host_block_problems


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_repos": (
        'nested_repo_checks',
    ),
    "wf_fast_check": (
        'fast_checks_validate',
    ),
    "wf_pr_record": (
        'pass_record_shape_problems',
    ),
    "wf_pr": (
        'pr_block_problems', '_pr_registry_names', 'previews_problems',
    ),
    "wf_pr_rules": (
        'pr_rules_validate',
    ),
    "wf_components": (
        'components_validate',
    ),
    "wf_repo_base": (
        '_repo_anchor_problems',
    ),
    "wf_teardown": (
        '_unstamped_set_warning',
    ),
    "wf_agenda_cmds": (
        'validate_agenda',
    ),
    "wf_task": (
        'validate_tasks',
    ),
}


def docs_size_warnings() -> list:
    """One advice line per durable doc (`docs/current/**/*.md`, a part file too) over the read cap's near line: split
    it to the soft cap. Advice only, in any workspace; `check`'s exit is unaffected (the caps: wf_caps.READ)."""
    docs = ROOT / "docs" / "current"
    if not docs.is_dir():
        return []
    out = []
    for path in sorted(docs.rglob("*.md")):
        size = path.stat().st_size if path.is_file() else 0
        if size <= READ.near:
            continue
        rel = path.relative_to(ROOT).as_posix()
        where = "over the hard cap" if size > READ.hard else "over the near line"
        if path.parent == docs:
            how = (f"split it: the doc keeps the headings readers address and its newest text; older whole H2 sections, or a "
                   f"long list's oldest lines cut at a phase boundary, move byte for byte to docs/current/{path.stem}/NN.md "
                   f"(a higher number is newer), each at most the soft cap, named in one line at the doc's head")
        else:
            how = "split it into another part file of its folder, each at most the soft cap, and name it in the doc's head line"
        out.append(f"{rel} is {size:,} B, {where} ({READ.near:,} B; one Read holds {READ.hard:,} B): {how} "
                   f"(soft cap {READ.soft:,} B), never trimmed to just under the line")
    return out


def validate() -> int:
    errors: list = []
    warnings: list = []
    phases = all_active_phases()
    seen_phases, seen_slices = set(), set()
    seen_branches: dict = {}
    all_slice_ids = {s["id"] for p in phases for s in p["slices"]}
    archived_ids = archived_phase_ids()
    for p in phases:
        if p["id"] in seen_phases:
            errors.append(f"duplicate phase id: {p['id']}")
        seen_phases.add(p["id"])
        # Ids: all three shapes are valid and nothing is renamed, so these two only WARN -- an adopter's
        # history must keep validating. Creation is the hard gate (phase new refuses either case).
        if not PHASE_ID_RE.fullmatch(str(p["id"])):
            warnings.append(f"phase id {p['id']!r} has an unknown shape; expected P<n>-<tail> (P46-k2), P<n> (P12) or a minted P-<token> (P-7kq2) -- nothing renames it")
        if p["id"] in archived_ids:
            warnings.append(f"active phase {p['id']} has the same id as an archived phase; an archived id is spent, so lookups by id "
                            "(phase scope, the meter, events.jsonl) mix the two -- new phases are minted (phase new without --phase)")
        if p["status"] not in PHASE_STATUSES:
            errors.append(f"invalid phase status {p['id']}: {p['status']}")
        review_status = p.get("review", {}).get("status")
        if p["status"] == "done" and review_status != "pass":
            errors.append(f"phase {p['id']} is done but review status is {review_status!r}; record a passing review with review")
        if p["status"] == "done":
            unfinished = [s["id"] for s in p["slices"] if not slice_closed(s)]  # done or dropped
            if unfinished:
                errors.append(f"phase {p['id']} is done but has unfinished slices: {', '.join(unfinished)}; a passing review closes the REVIEW slice")
        # A retired doc-consolidation field (`consolidation`, `consolidates`, `execution.consolidation`) from an
        # older install is ignored, never refused.
        # Optional parallel-execution block. Absent = default stream = nothing to check.
        if "execution" in p:
            execution = p.get("execution")
            if not isinstance(execution, dict):
                errors.append(f"phase {p['id']} has a non-object execution block: {execution!r}")
            else:
                mode = execution.get("mode")
                if mode not in EXECUTION_MODES and mode != PINNED_MODE:
                    errors.append(f"phase {p['id']} has invalid execution.mode {mode!r}; expected one of {sorted(EXECUTION_MODES | {PINNED_MODE})}")
                elif mode == PINNED_MODE:
                    pass  # v42's legacy pin to the default stream: no branch, no worktree, nothing else to check
                else:
                    branch = execution.get("branch")
                    if not isinstance(branch, str) or not branch.strip():
                        errors.append(f"phase {p['id']} is parallel but has no execution.branch; the branch name is the stream key")
                    elif branch in seen_branches:
                        errors.append(f"duplicate execution.branch {branch!r}: {seen_branches[branch]} and {p['id']}")
                    else:
                        seen_branches[branch] = p["id"]
                    worktree = execution.get("worktree")
                    if worktree is not None and not isinstance(worktree, str):
                        errors.append(f"phase {p['id']} has invalid execution.worktree {worktree!r}; expected a path string or null")
                    errors.extend(_nested_execution_problems(p["id"], execution))
                    if "repos" in execution:  # P40.S6: a worktree set's repo half (multi-repo only)
                        _nested_execution_repo_problems(p["id"], execution, errors, warnings)
                    unstamped = _unstamped_set_warning(p["id"], execution)  # P40.S8: nested only, a live host worktree only
                    if unstamped:
                        warnings.append(unstamped)
        # Optional operator acceptance gate. Absent = legacy phase = nothing to check and
        # NO warning: nagging every pre-v32 phase on every run would clutter the dashboards.
        if "acceptance" in p:
            acceptance = p.get("acceptance")
            if not isinstance(acceptance, dict):
                errors.append(f"phase {p['id']} has a non-object acceptance block: {acceptance!r}")
            else:
                required = acceptance.get("required")
                if not (required is None or isinstance(required, bool)):
                    errors.append(f"phase {p['id']} has invalid acceptance.required {required!r}; expected true (operator-visible), false (waived) or null (undeclared)")
                for field in ("walkthrough", "note", "requested_at", "cleared_at", "words"):
                    value = acceptance.get(field)
                    if value is not None and not isinstance(value, str):
                        errors.append(f"phase {p['id']} has invalid acceptance.{field} {value!r}; expected a string or null")
                if p["status"] == "done" and required is True and not acceptance.get("cleared_at"):
                    errors.append(f"phase {p['id']} is done but its operator acceptance gate was never cleared; the operator must walk the running product (gate {p['id']} open, then clear --words)")
        # Optional host anchors (P28): written only by a nested install's phase new / passing review.
        # Absent = an at-root or pre-nested phase = nothing to check.
        if "host_anchors" in p:
            anchors = p.get("host_anchors")
            if not isinstance(anchors, dict):
                errors.append(f"phase {p['id']} has a non-object host_anchors block: {anchors!r}")
            else:
                for key, value in anchors.items():
                    if key not in HOST_ANCHOR_KEYS:
                        errors.append(f"phase {p['id']} has unknown host_anchors.{key}; expected only {', '.join(HOST_ANCHOR_KEYS)}")
                    elif value is not None and not (isinstance(value, str) and re.fullmatch(r"[0-9a-f]{7,64}", value)):
                        errors.append(f"phase {p['id']} has invalid host_anchors.{key} {value!r}; expected a host commit sha or null")
        if "repo_anchors" in p and nested_repos():
            _repo_anchor_problems(p, errors, warnings)
        # P51: the PR block. Absent = a phase from before P51 = nothing to check, and no warning.
        if "pr" in p:
            errors.extend(f"phase {p['id']} {problem}" for problem in pr_block_problems(p["pr"], _pr_registry_names()))
        # The previews `pr preview` writes (a top-level key: the strict pr block takes no new one). Absent = nothing.
        if "previews" in p:
            errors.extend(f"phase {p['id']} {problem}" for problem in previews_problems(p["previews"], p.get("pr")))
        # P125: the pass record. `pass_record` is phase new's stamp (1; 2 from 0.38.0, both read the same); the
        # record, when one exists, must hold its shape.
        if "pass_record" in p and p.get("pass_record") not in (1, 2):
            errors.append(f"phase {p['id']} has invalid pass_record {p.get('pass_record')!r}; expected 1 or 2 (phase new's stamp)")
        errors.extend(f"phase {p['id']} topics/review-record.json {problem}" for problem in pass_record_shape_problems(ACTIVE / p["id"]))
        if not (ACTIVE / p["id"] / "intent.md").exists():
            warnings.append(f"phase {p['id']} has no intent.md (expected {p['id']}/intent.md); capture operator intent via the create-phase skill")
        # Bounded notebook (v35). Warnings only: `validate` prints them and still exits 0.
        # A `done` phase is skipped for the budget: its notebook is closed history waiting
        # to be archived, so "rewrite it under budget" is advice nobody can act on -- the
        # check must bite while the phase is still running (that includes `in_review`).
        notebook = ACTIVE / p["id"] / "phase.md"
        lines_n, bytes_n = phase_md_size(notebook.parent)
        if p["status"] != "done" and bytes_n > PHASE_MD_BUDGET:
            warnings.append(f"phase {p['id']}: phase.md is {lines_n} lines / {bytes_n} bytes, over the notebook budget of {PHASE_MD_BUDGET} bytes (move it down to {PHASE_MD_TARGET}); {notebook_sections_hint(notebook.parent)}")
        if p["status"] != "done" and notebook.exists():  # per section (design §4): over its budget, or long entries
            for section in notebook_report(p["id"], notebook.read_text(encoding="utf-8"))["flagged"]:
                warnings.append(f"phase {p['id']}: phase.md {notebook_section_line(section)}")
        for heading, pos, rel, block in dangling_pointers(notebook.parent):  # every active phase: a lost decision
            what = f"has no block `{block}`" if block is not None else "does not exist"
            warnings.append(f"phase {p['id']}: phase.md ## {heading} entry {pos} points at {rel}, which {what}: the moved entry is lost "
                            f"(restore the topic from git, or rewrite the pointer; the form `<gist> → [topics/<slug>.md](...) § {heading} <label>` is the one `section --to-topic` writes)")
        for s in p["slices"]:
            if s["id"] in seen_slices:
                errors.append(f"duplicate slice id: {s['id']}")
            seen_slices.add(s["id"])
            if s["phase_id"] != p["id"]:
                errors.append(f"slice phase mismatch: {s['id']} says {s['phase_id']}, folder phase is {p['id']}")
            if s["status"] not in SLICE_STATUSES:
                errors.append(f"invalid slice status {s['id']}: {s['status']}")
            # Warning, never an error: creation is the hard gate (see SLICE_KINDS), and
            # history an adopting repo cannot change must not break its validate.
            if s.get("kind") not in SLICE_KINDS:
                warnings.append(f"slice {s['id']} has unknown kind {s.get('kind')!r}; expected one of {sorted(SLICE_KINDS)} -- edit slice.json to one of them")
            if s["status"] == "ready" and not (ROOT / s["path"] / "plan.md").exists():
                errors.append(f"slice {s['id']} is ready but has no plan.md; ready asserts an operator-approved plan exists")
            if "pending" in s:  # the typed pending record (v61): {kind, on_words, since}, only while pending
                record = s.get("pending")
                if s["status"] != "pending":
                    errors.append(f"slice {s['id']} is {s['status']} but carries a pending record; slice status clears it when a slice leaves pending -- remove the key")
                elif not isinstance(record, dict) or set(record) != {"kind", "on_words", "since"}:
                    errors.append(f"slice {s['id']} has a malformed pending record {record!r}; expected {{kind, on_words, since}} (slice status {s['id']} pending --stop-kind ... --on-words ...)")
                else:
                    if record.get("kind") not in SLICE_STOP_KINDS and record.get("kind") not in RETIRED_STOP_KINDS:
                        errors.append(f"slice {s['id']} has unknown pending kind {record.get('kind')!r}; expected one of {list(SLICE_STOP_KINDS)}")
                    if not isinstance(record.get("on_words"), str) or not record["on_words"].strip():
                        errors.append(f"slice {s['id']}'s pending record has no on_words (what the operator's words will do)")
                    if not isinstance(record.get("since"), str) or not record["since"].strip():
                        errors.append(f"slice {s['id']}'s pending record has no since timestamp")
            for dep in s.get("depends_on", []):
                if dep not in all_slice_ids:
                    errors.append(f"missing dependency for {s['id']}: {dep}")
            declaration_checks(p, s, errors, warnings)  # P42: declared slices only; silent without the marker
    state = read_json(WORKS / "state.json") if (WORKS / "state.json").exists() else {}
    if state.get("current_phase") and state["current_phase"] not in seen_phases:
        errors.append(f"state current_phase does not exist: {state['current_phase']}")
    if state.get("current_slice") and state["current_slice"] not in seen_slices:
        errors.append(f"state current_slice does not exist: {state['current_slice']}")
    validate_agenda(errors, warnings)  # the agenda, its threads, and an unfolded works/deferred/ (agenda-fold)
    validate_tasks(errors, warnings)  # works/tasks/*.json (wf_task)
    held = sorted(d.name for d in (ARCHIVED.iterdir() if ARCHIVED.is_dir() else []) if (d / HELD_MARKER).is_file())
    if held:
        warnings.append(f"{len(held)} archived phase folder(s) hold {HELD_MARKER} (first {held[0]}): unlink --from-disk "
                        "kept them, offline, so their phase ids stay spent; the files each note names are held only in "
                        "sikstack, not on this disk")
    # Nested personal install (P28): a malformed marker is an ERROR, so a broken nested install is
    # never mistaken for at-root mode; the host must be a git work tree (phase scope and the
    # product commits read it). Silent at root -- no marker, nothing checked.
    if NESTED is not None:
        marker = shown(ROOT / NESTED_MARKER)
        errors.extend(f"{marker}: {problem}" for problem in NESTED_PROBLEMS)
        unknown = sorted(set(NESTED) - set(NESTED_KEYS) - set(NESTED_OPTIONAL_KEYS) - set(NESTED_NOTE_KEYS))
        if unknown:
            warnings.append(f"{marker}: unknown field(s) {', '.join(unknown)} (schema {NESTED_SCHEMA} reads only {', '.join(NESTED_KEYS + NESTED_OPTIONAL_KEYS)})")
        if "converted_from" in NESTED:
            warnings.extend(f"{marker}: {problem} (the --to-multi-repo record; only the CLAUDE.local.md line reads it)"
                            for problem in _converted_from_problems(NESTED["converted_from"]))
        if HOST_ROOT is not None and HOST_ROOT.is_dir():
            try:
                proc = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=str(HOST_ROOT), capture_output=True, text=True, timeout=10)
            except Exception:  # noqa: BLE001 - no git binary: say so, never fail on it
                warnings.append(f"git is not available, so the nested install's host {HOST_ROOT} cannot be confirmed as a git work tree")
            else:
                if proc.returncode != 0 or proc.stdout.strip() != "true":
                    errors.append(f"nested install: the host {HOST_ROOT} is not a git work tree (phase scope and the host product commits need one)")
        if nested_repos() and HOST_ROOT is not None and HOST_ROOT.is_dir():
            nested_repo_checks(errors, warnings)
        warnings.extend(host_block_problems)  # a CLAUDE.local.md repo-lines rewrite that failed (wf_host_block)
    pr_rules_validate(errors)  # P51: the marker's pr_rules key, where present
    components_validate(errors)  # P144: the marker's components key, where present
    fast_checks_validate(errors)  # P155: the marker's fast_checks key, where present
    warnings.extend(docs_size_warnings())
    for w in warnings:
        print(f"warning: {w}")
    if errors:
        print("Workflow validation failed:")
        for e in errors:
            print(f"- {e}")
        return 1
    print("Workflow validation passed.")
    return 0
