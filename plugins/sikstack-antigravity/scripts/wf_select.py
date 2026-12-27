"""Brief names (what an operator may type for an id), acceptance, streams and the current phase, the ready set and
slice declarations."""
from __future__ import annotations

import re
import subprocess

from wf_store import ROOT
from wf_model import (
    ACTIVE, AGENDA_ID_RE, full_slice_id, ID_MODE_WORDS, ID_TAIL_LENGTH, ID_TAIL_PATTERN, ID_TOKEN_PATTERN,
    PHASE_ID_PATTERN, PHASE_ID_RE, read_json, slice_closed, TASK_ID_RE,
)
from wf_ids import (
    agenda_folder_ids, archived_phase_ids, id_number, id_sort_key, phase_execution, slice_dirs, task_file_ids,
    visible_ids,
)


# Brief names: what an operator may TYPE for an id, and the one place it becomes the id as stored. A
# numbered id is typed by its number: `46`, `p46`, `P46` name `P46-k2` while it is the only phase numbered
# 46 (an exact stored `P46` always wins), and `46-k2`, `p46-K2` name it always -- the tail is needed only when
# two branches each made a P46. v73's minted ids keep their brief forms: `7kq2`, `P-7kq2`, `p-7KQ2` are
# `P-7kq2` (a token needs a letter, is never a mode word, and keeps its dash once the prefix is written:
# `P7kq2` names nothing; `46k2` is the token `P-46k2`, never a tailed id). An agenda item is a number and a tail
# (`7`, `A7-m3`). Two contexts, both in `normalize_id_args`, the ONE choke point after argparse:
# CREATING an id (`phase new --phase`, `agenda-add --id`) reads the form statically (`brief_id`: `46` is `P46`);
# REFERENCING one (every other argument) looks a number up among the stored ids (`resolve_id_ref`).
ID_ARG_KINDS = {"P": "phase", "A": "agenda", "T": "task"}
PHASE_ARG_HELP = ("the phase, in any brief form: 46 or P46 (numbered; type the tail, 46-k2, only when two phases share"
                  " the number), 7kq2 or P-7kq2 (a v73 id), any case")
ID_ARG_EXAMPLES = {"P": ("P46-k2", "46", "P12", "P-7kq2", "7kq2"), "A": ("A7-m3", "7"),
                   "T": ("T7-m3", "7")}  # an agenda or task id has no old or minted-token shape
TAILED_ONLY = ("A", "T")  # the kinds whose id is always a number and a tail: never untailed, never a v73 token


def brief_id(prefix: str, raw) -> "str | None":
    """The id `raw` names read STATICALLY (prefix `P` for a phase, `A` for an agenda item, `T` for a task), or None when it is
    no brief form: the optional `P`/`p` and digits (`P46`; leading zeros dropped),
    the same plus a dash and a valid tail (`P46-k2`, the tail lowercased), or the optional `P-`/`p-` and four
    v73 token symbols with a letter and no mode word (`P-7kq2`). A number is not looked up here."""
    text = str(raw).strip()
    number = re.fullmatch(rf"{prefix}?([0-9]+)", text, re.I)
    if number:
        return f"{prefix}{int(number.group(1))}"
    tailed = re.fullmatch(rf"{prefix}?([0-9]+)-([0-9A-Za-z]{{{ID_TAIL_LENGTH}}})", text, re.I)
    if tailed and re.fullmatch(ID_TAIL_PATTERN, tailed.group(2).lower()):
        return f"{prefix}{int(tailed.group(1))}-{tailed.group(2).lower()}"
    if prefix in TAILED_ONLY:  # an agenda or task id has no v73 token shape: `7kq2` and `A-7kq2` name none
        return None
    token = re.fullmatch(rf"(?:{prefix}-)?({ID_TOKEN_PATTERN})", text, re.I)
    if token and not token.group(1).isdigit() and token.group(1).lower() not in ID_MODE_WORDS:
        return f"{prefix}-{token.group(1).lower()}"
    return None


def id_arg_refusal(prefix: str, raw) -> str:
    """Why `raw` is not a phase (`P`) id, with the three shapes that are; an agenda item (`A`) or a task (`T`)
    has one shape, a number and a tail."""
    text = str(raw).strip()
    if prefix in TAILED_ONLY:
        tailed, number = ID_ARG_EXAMPLES[prefix]
        return (f"{raw!r} is not {'an agenda' if prefix == 'A' else 'a task'} id: write {number} or {tailed} (the tail"
                f" typed only when two share the number)")
    tailed, number, old, minted, bare = ID_ARG_EXAMPLES[prefix]
    msg = (f"{raw!r} is not a {ID_ARG_KINDS[prefix]} id: write {number} or {tailed} (numbered, the tail typed only when"
           f" two share the number), {old} (an old numbered id), or {bare} or {minted} (a minted v73 id)")
    lone = re.fullmatch(rf"{prefix}({ID_TOKEN_PATTERN})", text, re.I)
    if lone:
        msg += f"; a minted id keeps its dash: {prefix}-{lone.group(1).lower()} (or just {lone.group(1).lower()})"
    return msg


def lookup_id_number(prefix: str, number: int, stored=None) -> tuple:
    """`(id, tailed)` for the number `number` of this kind: an exact stored `P46` wins (`(P46, [])`); else the
    stored `P46-<tail>` ids -- exactly one gives `(it, [it])`, none `(None, [])`, several `(None, [them, sorted])`.
    `stored` defaults to `visible_ids(prefix)`; an active `P46` folder answers without reading the rest."""
    exact = f"{prefix}{number}"
    if stored is None:
        if prefix == "P" and (ACTIVE / exact).is_dir():
            return exact, []
        stored = visible_ids(prefix)
    if exact in stored:
        return exact, []
    tailed = sorted((i for i in stored if str(i).startswith(prefix) and (id_number(i) or (None, None))[0] == number
                     and id_number(i)[1]), key=id_sort_key)
    return (tailed[0] if len(tailed) == 1 else None), tailed


def id_number_refusal(prefix: str, raw, number: int, tailed: list) -> str:
    """Why the number `raw` names no single id: no stored id has it, or several tailed ids share it."""
    kind = ID_ARG_KINDS[prefix]
    if tailed:
        return (f"{str(raw).strip()!r} names {len(tailed)} {kind}s numbered {number}: {', '.join(tailed)} -- type the tail"
                f" (e.g. {tailed[0]} or {tailed[0][1:]})")
    if prefix in TAILED_ONLY:  # an agenda or task id is never untailed
        where = "in the agenda" if prefix == "A" else "under works/tasks/"
        return f"{str(raw).strip()!r} names no {kind}: none is {prefix}{number}-<tail> {where}"
    return f"{str(raw).strip()!r} names no {kind}: none is {prefix}{number} or {prefix}{number}-<tail>, active or archived"


def _stored_id_named(prefix: str, text: str) -> bool:
    """True when an id of a shape `brief_id` does not know is held exactly as typed (an old install's folder is
    never made unreachable): an active or archived phase, an agenda item or a task."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", text) or text in (".", ".."):
        return False
    if prefix == "A":
        return text in agenda_folder_ids()
    if prefix == "T":
        return text in task_file_ids()
    return (ACTIVE / text).is_dir() or text in archived_phase_ids()


def resolve_id_arg(prefix: str, raw) -> str:
    """A phase (`P`), agenda item (`A`) or task (`T`) id as typed when CREATING one -> the id as stored, read
    statically (`46` is `P46`); SystemExit with the shapes when it is no id. An id already in a stored shape
    (`PHASE_ID_RE` / `AGENDA_ID_RE` / `TASK_ID_RE`) is returned untouched."""
    text = str(raw).strip()
    if {"P": PHASE_ID_RE, "A": AGENDA_ID_RE, "T": TASK_ID_RE}[prefix].fullmatch(text):
        return text
    stored = brief_id(prefix, text)
    if stored is not None:
        return stored
    if _stored_id_named(prefix, text):
        return text
    raise SystemExit(id_arg_refusal(prefix, raw))


def resolve_id_ref(prefix: str, raw, stored=None) -> str:
    """A phase (`P`), agenda item (`A`) or task (`T`) id as typed when REFERENCING one -> the stored id: a bare number
    (`46`, `p46`, `P46`) is looked up (`lookup_id_number`: an exact `P46` wins, else the one `P46-<tail>`), and
    refused when it names none or several (the several listed); every other form reads as `resolve_id_arg`."""
    number = re.fullmatch(rf"{prefix}?([0-9]+)", str(raw).strip(), re.I)
    if number:
        found, tailed = lookup_id_number(prefix, int(number.group(1)), stored)
        if found is None:
            raise SystemExit(id_number_refusal(prefix, raw, int(number.group(1)), tailed))
        return found
    return resolve_id_arg(prefix, raw)


def _resolve_slice_arg(raw: str) -> str:
    """A slice id typed as `<brief phase>.<suffix>` -> its stored phase part (`46.S1` -> `P46-k2.S1`, `p-7KQ2.S1`
    -> `P-7kq2.S1`). A bare suffix (`S1`), a full id, a phase part that is no brief form, and a number that names
    no phase pass untouched (the command reports it); a number several phases share is refused."""
    head, dot, suffix = raw.partition(".")
    if not dot or not head or PHASE_ID_RE.fullmatch(head) and not re.fullmatch(r"P[0-9]+", head):
        return raw
    number = re.fullmatch(r"[Pp]?([0-9]+)", head)
    if number:
        found, tailed = lookup_id_number("P", int(number.group(1)))
        if found is None and len(tailed) > 1:
            raise SystemExit(id_number_refusal("P", head, int(number.group(1)), tailed))
        return f"{found}.{suffix}" if found else raw
    stored = brief_id("P", head)
    return f"{stored}.{suffix}" if stored else raw


def normalize_id_args(args: argparse.Namespace) -> None:
    """The ONE choke point for an id typed on a command line, run once after argparse (in a linked checkout,
    once after the begin step's pull, so an id reads the tree sikstack holds: `cloud_boundary`): every `phase` /
    `--phase` argument is a phase id, and the `slice` attribute (positional `slice` and `--slice`) a slice whose
    phase part may be brief (`46.S1`). CREATING an id (`phase new --phase`, `agenda-add --id`) reads it
    statically; every other argument REFERENCES a stored id (`resolve_id_ref`). `--depends-on` stays full-form.
    A command then only ever sees the stored shape."""
    cmd = getattr(args, "cmd", None)
    phase = getattr(args, "phase", None)
    if isinstance(phase, str):
        args.phase = resolve_id_arg("P", phase) if cmd == "phase new" else resolve_id_ref("P", phase)
    # The agenda (P66): `agenda_ids` (every item command's positional ids, a list) and agenda-move's
    # `--before`/`--after` REFERENCE stored items, in the order typed, so a bulk call is refused at its first bad
    # id; `agenda-add --id` CREATES one, read statically (`13-N1` is `A13-n1`) and checked by agenda_add.
    agenda_ids = getattr(args, "agenda_ids", None)
    if isinstance(agenda_ids, list):
        args.agenda_ids = [resolve_id_ref("A", raw) for raw in agenda_ids]
    for attr in ("before_id", "after_id"):
        if cmd == "agenda-move" and isinstance(getattr(args, attr, None), str):
            setattr(args, attr, resolve_id_ref("A", getattr(args, attr)))
    if cmd in ("agenda-add", "agenda-split") and isinstance(getattr(args, "id", None), str):
        args.id_typed = args.id
        args.id = brief_id("A", args.id) or args.id.strip()
    # `phase new --agenda` REFERENCES an item (S2 links); the command then refuses an id of a stored shape that
    # names no item (`A99-zz`), before anything is written.
    if cmd == "phase new" and isinstance(getattr(args, "agenda", None), str):
        args.agenda = resolve_id_ref("A", args.agenda)
    # A task (0.17.0): `task done` / `task drop` REFERENCE a stored task (`1`, `T1`, `1-ab`); drop's `--phase` (the
    # phase the task grew into) is kept as `into_phase`, never `phase`, so a leased phase's refusal never reads it.
    if cmd in ("task done", "task drop") and isinstance(getattr(args, "task_id", None), str):
        args.task_id = resolve_id_ref("T", args.task_id)
    if cmd == "task drop" and isinstance(getattr(args, "into_phase", None), str):
        args.into_phase = resolve_id_ref("P", args.into_phase)
    slice_arg = getattr(args, "slice", None)
    if isinstance(slice_arg, str):
        args.slice = _resolve_slice_arg(slice_arg.strip())
    if cmd == "mark-committed" and isinstance(getattr(args, "mark_slices", None), list):
        args.mark_slices = [_resolve_slice_arg(s.strip()) for s in args.mark_slices]


def new_acceptance() -> dict:
    """A fresh, undeclared operator acceptance gate. Five fields, no more."""
    return {"required": None, "walkthrough": None, "requested_at": None, "cleared_at": None, "note": None}


def phase_acceptance(data) -> dict:
    """The phase's operator acceptance gate, or None when the phase carries none (legacy).

    Fields: `required` (null undeclared, true operator-visible, false waived), `walkthrough` and `requested_at`
    (`gate <P> open`), `cleared_at` and `words` (`gate <P> clear --words`: the operator's literal words; a clear
    from before v102 has none and still reads as cleared), `note` (the clear's note or the waive reason). No block
    is legacy: `review --verdict pass` is allowed with one advisory line. Read the block only through here.
    """
    if not isinstance(data, dict):
        return None
    acceptance = data.get("acceptance")
    if not isinstance(acceptance, dict):
        return None
    required = acceptance.get("required")
    if not (required is None or isinstance(required, bool)):
        return None
    return acceptance


def acceptance_gate_is_open(data) -> bool:
    """True when the phase is waiting on the operator to walk the running product."""
    acceptance = phase_acceptance(data)
    return bool(acceptance and acceptance.get("required") is True
                and acceptance.get("requested_at") and not acceptance.get("cleared_at"))


def git_current_branch() -> str:
    """The checkout's current branch name, or None (detached HEAD, no git, not a repo).

    `symbolic-ref` first because it is right on a branch that has no commit yet (where
    `rev-parse --abbrev-ref HEAD` fails); `rev-parse` as the fallback. Any failure is
    silent: a workspace without git, or outside a repo, must keep working unchanged.
    """
    for cmd in (["git", "symbolic-ref", "--short", "-q", "HEAD"], ["git", "rev-parse", "--abbrev-ref", "HEAD"]):
        try:
            proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=10)
        except Exception:  # noqa: BLE001 - git is optional; fall back to the default stream
            return None
        if proc.returncode != 0:
            continue
        branch = proc.stdout.strip()
        if not branch or branch == "HEAD":  # empty, or detached HEAD
            return None
        return branch
    return None


def current_stream(phases: list) -> str:
    """The parallel stream this checkout is in, or None for the default stream.

    Stream membership is the current git branch matched against the phases' stamped
    `execution.branch` -- which works identically in a `git worktree` and in a plain
    clone on another machine, and needs no marker file. Git is consulted only when at
    least one active phase is actually opted in, so an untouched workspace never shells out.
    In a nested install (P35) the key is the NESTED repo's branch -- `git_current_branch()` reads
    ROOT, the repo that owns the state -- never the host's, whose branch names follow the host's
    custom and carry no workspace IDs.
    """
    branches = set()
    for phase in phases:
        execution = phase_execution(phase)
        if execution and execution.get("branch"):
            branches.add(execution["branch"])
    if not branches:
        return None
    branch = git_current_branch()
    return branch if branch in branches else None


def stream_phases(phases: list, stream) -> list:
    """The phases the current stream may select from.

    Default stream (`stream` is None): every phase except the ones running in their own worktree (a pinned phase has no branch and stays here).
    Parallel stream: only the phase stamped with that branch. Selection, and therefore the
    `works/state.json` pointer and the `pending` halt, is scoped to one stream this way;
    the dashboards still list every active phase folder.
    """
    scoped = []
    for phase in phases:
        execution = phase_execution(phase)
        if stream is None:
            if execution is None:
                scoped.append(phase)
        elif execution and execution.get("branch") == stream:
            scoped.append(phase)
    return scoped


def selectable_slices(phase: dict, slices=None) -> list:
    """The open slices the pointer may select, by order: every slice neither `done` nor `dropped`."""
    slices = phase.get("slices", []) if slices is None else slices
    return [s for s in slices if not slice_closed(s)]


RUNNING_PHASE = ("in_progress", "in_review", "pending")  # the statuses that hold the pointer past a planned phase


def resolve_current(phases: list) -> tuple:
    """`(phase, slice, next slice)` of the pointer over `phases` (one stream's, by order). The pointer follows the
    running phase: the first phase by order that is running (RUNNING_PHASE: in progress, in review, or pending on the
    operator), and only when none is, the first phase not done (planned or blocked, as before). So a running phase
    holds the pointer, and its stops halt the run, even with an older planned phase ahead of it, which the worktree
    hint then names (wf_merge.parallel_start_hint); a blocked phase, which runs nothing, never takes the pointer from
    an older planned phase. Two running phases keep phase order, and a phase another stream runs is not in `phases`
    (stream_phases)."""
    open_phases = [p for p in phases if p.get("status") != "done"]
    started = [p for p in open_phases if p.get("status") in RUNNING_PHASE]
    for phase in (started or open_phases)[:1]:
        current_phase = phase["id"]
        if phase.get("status") in ("blocked", "pending"):
            return current_phase, None, None
        open_slices = selectable_slices(phase)
        if open_slices:
            return current_phase, open_slices[0]["id"], open_slices[1]["id"] if len(open_slices) > 1 else None
        return current_phase, None, None
    return None, None, None


def operator_wait_target(phases: list, current_phase, current_slice):
    """The phase or slice id awaiting operator co-work (status `pending`), else None.
    `pending` means the operator must validate or run something; selection halts
    until it is cleared back to `in_progress`. Distinct from `blocked`."""
    for phase in phases:
        if phase["id"] != current_phase:
            continue
        if phase.get("status") == "pending":
            return phase["id"]
        cur = next((s for s in phase["slices"] if s["id"] == current_slice), None)
        if cur and cur.get("status") == "pending":
            return current_slice
        return wave_wait_target(phase)  # P42: a declared phase's pending slice anywhere by order; None otherwise
    return None


# The ready set (P42): several slices of one phase in flight at once. A slice created with `--depends-on <id>`
# (repeatable) or `--depends-on none` is DECLARED: its slice.json carries `"depends_declared": true` beside
# `depends_on`, and that list binds -- each id names a slice of the same phase ordered strictly before it, so
# `order` stays a topological order and the plain pointer (the first open slice) always has its dependencies
# done. Every other slice is UNDECLARED (every pre-v71 slice, an advisory pre-v71 list included) and, like the
# barrier kinds, runs alone. Stateless: recomputed from disk on every call, it writes nothing,
# and a phase with no declared slice prints, stores and halts exactly as before (the plain pointer above).
# A barrier is never a wave slice (P42.F1): while one is in_progress it holds the phase alone, nothing is
# ready, and -- unless wave slices also run -- no wave line prints, so a declared phase then reads exactly as
# an undeclared one in the same state (at an open acceptance gate the running REVIEW is the gate's, not a
# returned wave slice to finish). slice start warns, never refuses, at a start the ready set would not make.
# One stop holds less than the phase: a DECLARED co-work slice waiting at its design stop (design_stop). It is still a
# barrier in every other state; while it waits, only what builds on it and every other barrier waits with it, and the
# independent declared slices are ready. An undeclared design slice's stop, and any other stop, holds everything.
DEPENDS_DECLARED = "depends_declared"
BARRIER_KINDS = ("decomposition", "review", "co-work")
STOP_STATUSES = ("pending", "blocked")
DEPENDS_ON_HELP = ("a slice of this phase ordered before this one (repeat the flag for several), or `none`; either form "
                   "DECLARES the slice: its dependencies bind, and /do-whole-phase may run it beside other declared slices "
                   "once they are done. Refused (nothing written) for an id of another phase, one not ordered strictly "
                   "before this slice, or `none` beside an id. Without the flag the slice is undeclared and runs alone. A declared co-work "
                   "slice still runs alone, but while it waits at its design stop only what names it here, directly or through "
                   "another slice, waits with it; undeclared, its stop holds everything")


def slice_declared(s) -> bool:
    return isinstance(s, dict) and s.get(DEPENDS_DECLARED) is True


def phase_declared(phase) -> bool:
    """True when any slice of the phase, done ones included, was created with --depends-on."""
    return isinstance(phase, dict) and any(slice_declared(s) for s in phase.get("slices", []))


def slice_barrier(s: dict) -> bool:
    """A barrier runs alone: a decomposition, review or co-work slice, and every undeclared slice
    (nobody stated its file set, so nothing can be shown disjoint from it)."""
    return s.get("kind") in BARRIER_KINDS or not slice_declared(s)


def design_stop(s: dict) -> bool:
    """A declared co-work slice waiting for the operator at its design stop (`pending`, typed `wave`): the one stop
    that holds only its own work (ready_set)."""
    record = s.get("pending")
    return (s.get("kind") == "co-work" and slice_declared(s) and s.get("status") == "pending"
            and isinstance(record, dict) and record.get("kind") == "wave")


def builds_on(slices: list, ids) -> set:
    """The ids of the slices whose `depends_on` names one of `ids`, directly or through another slice, whatever the
    status of the one between (a design reopened after its first builder was done still holds the second)."""
    held, grew = set(ids), True
    while grew:
        more = {s.get("id") for s in slices if s.get("id") not in held and held & set(s.get("depends_on") or [])}
        held |= more
        grew = bool(more)
    return held - set(ids)


def _order_of(s: dict):
    order = s.get("order", 999999)
    return order if isinstance(order, (int, float)) else 999999


def ready_set(phase: dict) -> dict:
    """`{ready, running, stops, barrier, design}` of one phase: lists of slices by order, and `barrier` the first
    barrier `in_progress` (else None). `running` is the wave: the non-barrier slices `in_progress`; a barrier
    never joins it, it holds the phase alone. `stops` are the open slices `pending` or `blocked`; any stop but
    a design_stop, a barrier in progress, or the phase itself `pending`/`blocked`, leaves `ready` empty. `design` is
    the design stops when they are all that holds the phase, else empty: the walk then steps over them, and admits no
    other barrier and nothing that builds on one (builds_on). Else a walk over the
    open slices admits a barrier only as the first open slice with nothing running, ends at the first barrier
    either way, and admits a declared slice that is todo/ready with every dependency closed (`done`, or `dropped`:
    nothing more will come of it). So an undeclared phase's ready set is its first open slice when that can
    start: the pointer."""
    slices = phase.get("slices", [])
    done = {s.get("id") for s in slices if slice_closed(s)}
    open_slices = selectable_slices(phase, slices)
    in_progress = [s for s in open_slices if s.get("status") == "in_progress"]
    out = {"ready": [], "running": [s for s in in_progress if not slice_barrier(s)],
           "barrier": next((s for s in in_progress if slice_barrier(s)), None),
           "stops": [s for s in open_slices if s.get("status") in STOP_STATUSES], "design": []}
    if (not all(design_stop(s) for s in out["stops"]) or out["barrier"] is not None
            or phase.get("status") in STOP_STATUSES + ("done",)):
        return out
    out["design"] = out["stops"]
    held = builds_on(slices, [s["id"] for s in out["design"]]) if out["design"] else set()
    for i, s in enumerate(open_slices):
        startable = s.get("status") in ("todo", "ready")
        if design_stop(s):
            continue
        if slice_barrier(s):
            if i == 0 and startable and not out["running"] and not out["design"]:
                out["ready"].append(s)
            break
        if startable and s.get("id") not in held and all(dep in done for dep in s.get("depends_on") or []):
            out["ready"].append(s)
    return out


def goes_on_beside(wave: dict) -> bool:
    """True while design stops alone hold the phase and something is ready or running beside them: the run shows the
    operator the design's report and goes on (`next`, the card). With nothing beside it, a design stop halts the run."""
    return bool(wave["design"] and (wave["ready"] or wave["running"]))


def beside_design(phase: dict, slice_id: str) -> list:
    """The later slices that may run while the declared design `slice_id` waits at its stop, by order: ready_set asked
    again and again, everything before the design closed and each slice it lists then closed too. Pure (phase rounds)."""
    slices = [dict(s) for s in phase.get("slices", [])]
    at = next(i for i, s in enumerate(slices) if s.get("id") == slice_id)
    for i, s in enumerate(slices):
        if not slice_closed(s):
            s["status"] = "done" if i < at else "todo"
    slices[at].update(status="pending", pending={"kind": "wave"})
    found, plan = [], {"id": phase.get("id"), "status": "in_progress", "slices": slices}
    while True:
        ready = ready_set(plan)["ready"]
        if not ready:
            return [s for s in slices if s in found]
        for s in ready:
            s["status"] = "done"
            found.append(s)


def wave_wait_target(phase: dict):
    """operator_wait_target's widening: the id of a declared phase's first `pending` slice, else None."""
    stop = next((s for s in phase.get("slices", []) if s.get("status") == "pending"), None) if phase_declared(phase) else None
    return stop["id"] if stop else None


def _slice_ids(slices) -> str:
    return ",".join(s["id"] for s in slices) or "none"


def _wave_stops(phase: dict, wave: dict) -> list:
    stops = [f"{s['id']} ({s.get('status')})" for s in wave["stops"]]
    return ([f"phase {phase['id']} ({phase.get('status')})"] if phase.get("status") in STOP_STATUSES else []) + stops


def wave_held(wave: dict) -> bool:
    """True while a barrier runs alone (no wave slice beside it): a single-slice run that the plain pointer's
    lines carry, so the phase prints no wave line and reads as an undeclared phase does (P42.F1)."""
    return wave["barrier"] is not None and not wave["running"]


def wave_lines(phase) -> list:
    """`next` lines for a declared phase: `ready_slices=` and `running_slices=`. Empty for an
    undeclared phase (or None), so those outputs stay byte-identical there, and while a barrier holds the phase."""
    if not phase_declared(phase):
        return []
    wave = ready_set(phase)
    if wave_held(wave):
        return []
    stops = _wave_stops(phase, wave)
    ready = f"ready_slices={_slice_ids(wave['ready'])}"
    running = f"running_slices={_slice_ids(wave['running'])}"
    if wave["design"]:
        ready += (f" -- beside the design stop of {_slice_ids(wave['design'])}: nothing that builds on it, and no barrier "
                  "(a decomposition, a review, a design or an undeclared slice), starts until the operator's words")
    elif stops:
        ready += f" -- stopped by {', '.join(stops)}: nothing new starts while a stop is on disk"
        if wave["running"]:
            running += " -- already running beside the stop: wait for each, then finish and commit it"
    return [ready, running]


def _active_phase(phase_id):
    """One active phase as all_active_phases() reads it, its slices in order; None when there is none."""
    pdir = ACTIVE / phase_id if isinstance(phase_id, str) and phase_id else None
    if pdir is None or not (pdir / "phase.json").is_file():
        return None
    data = read_json(pdir / "phase.json")
    data["slices"] = [read_json(sdir / "slice.json") for sdir in slice_dirs(pdir)]
    return data


def start_warning(slice_id: str):
    """slice start's one `warning:` line in a declared phase (OQ3, P42.F1), for a start the ready set would not
    make: a declared slice with a dependency not yet `done` or that builds, through a closed slice, on a design waiting at
    its design_stop, or a barrier while another slice of the phase is `in_progress` or such a design waits (that design
    itself goes on beside a running slice, unwarned). None otherwise, and always None in an undeclared phase. It warns, never refuses."""
    try:
        phase = _active_phase(slice_id.split(".", 1)[0]) if isinstance(slice_id, str) else None
    except (OSError, ValueError, TypeError):  # an unreadable slice.json: the start goes on as before, unwarned
        return None
    if not phase_declared(phase):
        return None
    by_id = {s.get("id"): s for s in phase["slices"]}
    me = by_id.get(slice_id)
    if me is None:
        return None
    reasons = []
    if slice_declared(me):
        deps = [f"{dep} ({by_id[dep].get('status')})" if dep in by_id else f"{dep} (missing)"
                for dep in me.get("depends_on") or [] if not slice_closed(by_id.get(dep))]
        if deps:
            reasons.append(f"depends on {', '.join(deps)}, not done yet")
    waiting = [s["id"] for s in phase["slices"] if design_stop(s) and s.get("id") != slice_id]
    waits = f"{', '.join(waiting)} {'waits' if len(waiting) == 1 else 'wait'} for the operator at a design stop"
    if slice_barrier(me) and not design_stop(me):
        beside = [s["id"] for s in phase["slices"] if s.get("status") == "in_progress" and s.get("id") != slice_id]
        why = [f"{', '.join(beside)} {'is' if len(beside) == 1 else 'are'} in_progress"] if beside else []
        why += [waits] if waiting else []
        if why:
            reasons.append(f"is a barrier that runs alone, but {' and '.join(why)}")
    elif waiting and not reasons and slice_id in builds_on(phase["slices"], waiting):
        reasons.append(f"builds on a design through a slice already closed, and {waits}")
    if not reasons:
        return None
    return f"warning: {slice_id} {', and '.join(reasons)} -- the ready set would not start it; started anyway (slice start warns, never refuses)"


def parse_depends_on(values):
    """`--depends-on` values -> the declared ids (`[]` for `none`), or None when the flag is absent: an
    undeclared slice, created exactly as before. Refuses an empty value and `none` beside an id."""
    if values is None:
        return None
    raw = [v.strip() for v in values]
    ids = list(dict.fromkeys(v for v in raw if v.lower() != "none"))
    if "" in ids:
        raise SystemExit("--depends-on needs a slice id or none; refused, nothing was written")
    if ids and any(v.lower() == "none" for v in raw):
        raise SystemExit(f"--depends-on none declares no dependency and never stands beside a slice id (got: {', '.join(raw)}); refused, nothing was written")
    return ids


def declared_dependencies(phase_id: str, slice_id: str, order, values):
    """parse_depends_on, then rule 2 at creation: each id names an existing slice of the same phase, other
    than this one, ordered strictly before `order`. Refuses (SystemExit, nothing written) otherwise. A bare
    suffix (`S1`) is read as `slice new --slice` reads it: a slice of this phase."""
    ids = parse_depends_on(values)
    if not ids:
        return ids
    ids = list(dict.fromkeys(full_slice_id(phase_id, dep) for dep in ids))
    siblings = {s.get("id"): s for s in (read_json(d / "slice.json") for d in slice_dirs(ACTIVE / phase_id))}
    for dep in ids:
        if dep == slice_id:
            problem = "a slice cannot depend on itself"
        elif dep.split(".", 1)[0] != phase_id:
            problem = f"not a slice of phase {phase_id}; a declared dependency names a slice of the same phase"
        elif dep not in siblings:
            problem = f"phase {phase_id} has no such slice; create it first, ordered before {slice_id}"
        elif not _order_of(siblings[dep]) < order:
            problem = (f"it is ordered at {siblings[dep].get('order')}, not before {slice_id} at {order}; a declared dependency "
                       "comes strictly earlier by --order, so order stays a topological order")
        else:
            continue
        raise SystemExit(f"--depends-on {dep}: {problem}; refused, nothing was written")
    return ids


def declared_slice_lines(kind: str, deps, slice_id: str = "") -> list:
    """slice new's lines for a declared slice (none for an undeclared one). A barrier kind's dependencies gate nothing
    (ready_set admits a barrier only as the phase's first open slice and never reads its depends_on), so it gets one
    advice line instead; its marker still makes the phase a declared one (phase_declared), which validate warns of. A
    co-work slice's declaration is what lets the rest go on while it waits (design_stop), and its line says so."""
    if deps is None:
        return []
    if kind == "co-work":
        return [f"depends_on={','.join(deps) or 'none'} (declared design: it runs alone, in order; while it waits at its design "
                "stop, only what names it in --depends-on, directly or through another slice, and every barrier wait with it)"]
    if kind in BARRIER_KINDS:
        return [f"advice: {slice_id} is a barrier: it runs alone, in order, and its --depends-on is not read "
                "(validate warns; the declaration only marks the phase declared)"]
    return [f"depends_on={','.join(deps)} (declared: binding; /do-whole-phase starts it once these are done)" if deps else
            "depends_on=none (declared: no dependency; /do-whole-phase may start it beside other ready slices)"]


def declaration_checks(phase: dict, s: dict, errors: list, warnings: list) -> None:
    """validate's checks of one slice's declaration. Silent for a slice with no marker key at all (every
    undeclared slice), so an undeclared workspace's validate output is unchanged."""
    if DEPENDS_DECLARED not in s:
        return
    if s.get(DEPENDS_DECLARED) is not True:
        errors.append(f"slice {s['id']} has invalid {DEPENDS_DECLARED} {s.get(DEPENDS_DECLARED)!r}; expected true "
                      "(written by slice new --depends-on) or no key at all")
        return
    if s.get("kind") in BARRIER_KINDS and s.get("kind") != "co-work":  # a design's declaration narrows its stop
        warnings.append(f"slice {s['id']} declares its dependencies, but kind {s.get('kind')} is a barrier that runs alone: "
                        f"the declaration has no effect -- drop {DEPENDS_DECLARED} from its slice.json")
    orders = {x.get("id"): x for x in phase.get("slices", [])}
    for dep in s.get("depends_on") or []:
        if dep in orders and not _order_of(orders[dep]) < _order_of(s):
            errors.append(f"declared dependency of {s['id']} (order {s.get('order')}) on {dep} (order {orders[dep].get('order')}) "
                          "is not ordered before it; a declared dependency comes strictly earlier by order, so order stays a "
                          "topological order -- reorder one of them")
        elif dep not in orders and isinstance(dep, str) and re.fullmatch(rf"{PHASE_ID_PATTERN}\..+", dep) and dep.split(".", 1)[0] != phase["id"]:
            errors.append(f"declared dependency of {s['id']} on {dep} crosses phases; a declared dependency names a slice "
                          f"of the same phase ({phase['id']})")
