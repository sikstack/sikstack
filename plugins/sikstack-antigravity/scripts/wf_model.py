"""The workspace model: the works/ paths, the phase, slice, agenda and task statuses and kinds, the id shapes, the
notebook budgets, the main host checkout and the repo registry's readers, project facts, and the small readers
(`now_iso`, `slugify`, `read_json`, `_one_line`)."""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from wf_caps import READ
from wf_store import HOST_ROOT, NESTED, NESTED_PROBLEMS, ROOT


def _one_line(text) -> str:
    """A stored free-text value collapsed onto one printable line."""
    return " ".join(str(text).split())


WORKS = ROOT / "works"
ACTIVE = WORKS / "phases" / "active"
ARCHIVED = WORKS / "phases" / "archived"
# An archived folder that `unlink --from-disk` (offline) could not fill: it keeps the folder under its archive name
# (so `archived_phase_ids` reads its id from the name) and this note naming the files held only in sikstack; never a
# stub phase.json. validate warns once while any is left.
HELD_MARKER = "HELD_IN_SIKSTACK.md"
# The agenda (P66): one folder per item, `works/agenda/<AID>/agenda.json`, rewritten in place on every
# change and never moved -- a status is a field, not a folder. Its thread (0.3.0) is one file per entry under
# `works/agenda/<AID>/entries/`, written once and never rewritten (wf_agenda).
AGENDA = WORKS / "agenda"
# Tasks (0.17.0): one file per task, `works/tasks/<T>.json`, rewritten in place by `task done` / `task drop` (wf_task).
TASKS = WORKS / "tasks"
PHASE_STATUSES = {"planned", "in_progress", "in_review", "pending", "blocked", "done"}
SLICE_STATUSES = {"todo", "ready", "in_progress", "in_review", "changes_requested", "pending", "blocked", "done", "dropped"}
# A slice is closed when it is `done` (it landed) or `dropped` (0.66: it ended without landing, its note in
# `outcome`). Every "is it still open" reader asks slice_closed; "did it land" (the pass record's fix by, the
# meter's finished spans, completed_at, committed_at) still asks for `done` alone.
CLOSED_SLICE_STATUSES = ("done", "dropped")


def slice_closed(s) -> bool:
    return isinstance(s, dict) and s.get("status") in CLOSED_SLICE_STATUSES
# The typed pending record (v61): every operator stop says what kind it is and what the operator's words on
# return will do. Stored on the slice as `pending: {kind, on_words, since}` while it is `pending`, and
# cleared whenever it leaves `pending`. A closed set; `other` is the escape hatch.
SLICE_STOP_KINDS = {
    "wave": "a design stop (the design build is served on loopback; the operator reviews it at its URL)",
    "decision": "a question only the operator answers (DECOMP's design style, a needs_operator)",
    "operator-action": "the operator must run or provide something",
    "limit": "a usage limit with no reset time",
    "other": "anything else",
}
# A kind a retired flow typed (2.0.0 retired the in-product mockup): an older pending record still validates.
RETIRED_STOP_KINDS = ("mockup",)
# An agenda's STORED status. Proposed and In progress are never stored: both are derived from an agenda
# stored `open` (Proposed: it carries the optional `proposed` key -- an agent opened it, or someone proposed it
# back with agenda-propose -- and no one accepted it yet; In progress: a linked phase is not done), so a listing
# shows five statuses. AGENDA_SHOWN is the one table of their signed words, in the order the views list them.
# The engine writes only AGENDA_WRITTEN (0.6.0 retired Deferred: agenda-propose took agenda-defer's place); a
# `deferred` an older engine stored stays readable, reads as Proposed, and changes only by a command (accept,
# drop, solve, merge). The stored set never grows: an older engine refuses a fifth (P72).
AGENDA_STATUSES = {"open", "deferred", "solved", "dropped"}
AGENDA_WRITTEN = ("open", "solved", "dropped")
AGENDA_SHOWN = {"proposed": "Proposed", "open": "Open", "in_progress": "In progress", "solved": "Solved",
                "dropped": "Dropped"}
# agenda.json's keys, in the order every write gives them (any other key is kept, after these).
AGENDA_KEYS = ("id", "title", "note", "status", "order", "created_at", "changed_at", "outcome", "reason")
AGENDA_TITLE_MAX = 200
AGENDA_TITLE_REFUSAL = "Enter a title of 1–200 characters."  # the signed design's field error, word for word
REVIEW_VERDICTS = {"pass", "changes_requested", "blocked"}
# Ids (readable ids, after v83): an id the operator can say. New phase ids are the next
# NUMBER plus a two-symbol random tail -- `P46-k2`, `D92-x4`, slices `P46-k2.S1` -- the number one more than the highest
# numbered id of that kind the workspace can see (old `P45` and tailed `P45-m9` alike, archived included),
# the tail drawn with `secrets` from v73's alphabet (Crockford base32 in lowercase without the look-alikes
# `i l o u`) and holding at least one letter, so `P46-12` never reads as a range. Two branches that each
# make the next id draw the same number but (923 times in 924) different tails; a same-number same-tail
# pair surfaces as a git add/add conflict on the phase folder at merge, never a silent mix (no engine
# guard). Older ids are never renamed: v72's `P<n>` / `D<n>` and v73's minted `P-<token>` / `D-<token>`
# (4 symbols) stay valid beside the new shape. These patterns are the ONE predicate every reader of a
# stored id uses (a digit after `P` means numbered, with or without a tail; a dash after `P` means a v73
# token), and `id_sort_key` the one order a listing uses (numbered ids by number, then v73 tokens by
# creation). Slice ids keep their per-phase suffixes: `P46-k2.S1`, `P-7kq2.S1`, `P12.S1`.
ID_TOKEN_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
ID_TOKEN_PATTERN = "[0-9a-hjkmnp-tv-z]{4}"
ID_TAIL_LENGTH = 2
ID_TAIL_LETTERS = "abcdefghjkmnpqrstvwxyz"
# Two alphabet symbols, at least one a letter (never all digits): 32^2 - 10^2 = 924 tails per number.
ID_TAIL_PATTERN = "(?:[a-hjkmnp-tv-z][0-9a-hjkmnp-tv-z]|[0-9][a-hjkmnp-tv-z])"
ID_MODE_WORDS = frozenset({"gate", "plan"})  # `auto` and `only` cannot be drawn: u, o and l are not in the alphabet
PHASE_ID_PATTERN = rf"P(?:[0-9]+(?:-{ID_TAIL_PATTERN})?|-{ID_TOKEN_PATTERN})"
# An agenda item's id is always a number and a tail (`A7-m3`): it was born after v83, so no untailed `A7`
# and no v73 `A-<token>` shape exists for it. Its numbers are a sequence of their own.
AGENDA_ID_PATTERN = rf"A[0-9]+-{ID_TAIL_PATTERN}"
# A task's id (0.17.0) has the agenda's shape, `T7-m3`, and a number sequence of its own: one file per task,
# `works/tasks/<T>.json`, whose name is the id (wf_task).
TASK_ID_PATTERN = rf"T[0-9]+-{ID_TAIL_PATTERN}"
# A numbered id, tailed or not, any prefix (`D`: a deferred job's, read only by agenda-fold now): group 1 the
# number, group 2 the tail (None when untailed).
NUMBERED_ID_RE = re.compile(rf"[PDAT]([0-9]+)(?:-({ID_TAIL_PATTERN}))?")
SLICE_SUFFIX_PATTERN = "[A-Z][A-Z0-9]*"
PHASE_ID_RE = re.compile(PHASE_ID_PATTERN)
AGENDA_ID_RE = re.compile(AGENDA_ID_PATTERN)
TASK_ID_RE = re.compile(TASK_ID_PATTERN)
SLICE_ID_RE = re.compile(rf"({PHASE_ID_PATTERN})\.({SLICE_SUFFIX_PATTERN})")


def full_slice_id(phase_id: str, raw: str) -> str:
    """A slice id as stored: a bare suffix (`S1`, `F2`) is prefixed with its phase id (`P46-k2.S1`), so a
    slice of a phase the same command mints can be named before its id is known; a full id stays as is.
    `slice new --slice` and every `--depends-on` value read it."""
    return f"{phase_id}.{raw}" if re.fullmatch(SLICE_SUFFIX_PATTERN, raw) else raw
# An archive folder is `<yyyymmdd>_<hhmmss>_<phase id>_<slug>` (`_archive_one`); the slug is lowercase.
ARCHIVE_FOLDER_ID_RE = re.compile(rf"_({PHASE_ID_PATTERN})_")
# The slice kinds (workspace v34). `kind` routes real behavior -- `co-work` in particular means
# orchestrator-inline (the round's lifecycle and the operator's words stay on the main thread), so a
# typo like `cowork` reads as ordinary work. `slice new` makes an unknown kind with one advice: line
# (it routes on the high row, the safe direction) and `validate()` warns of it. `--risk` is not checked either: unrecognized values route
# high. A kind routes before `risk` is read (`slice_route`): decomposition, review and co-work to the high
# row, research (findings-only: no product code) to the research row, never the mid row.
SLICE_KINDS = {"implementation", "review", "decomposition", "research", "fix", "docs", "qa", "co-work"}
# Phase-notebook budget (v35; an index since v61): phase.md is read and written ONE SECTION at a
# time (`section`), so it is an index of what the next slice needs, not a store. Long
# material -- a contract, a signed-design summary -- lives in `topics/<slug>.md` beside it,
# linked by one line. The budget is the read kind's near line (wf_caps): still a WARNING, never an
# error, because a hard cap invites truncating exactly the notes that matter; the warning names the
# biggest sections so the fix is a move to `topics/` or to the slice's `result.md`, down to
# PHASE_MD_TARGET (the read kind's soft cap), never a deletion.
PHASE_MD_BUDGET = READ.near
PHASE_MD_TARGET = READ.soft
# Notebook entries: a section's entries are what `section --entry` reads and writes
# and what `--to-topic` moves (`notebook_entries` is the one parser). An entry over
# LONG_ENTRY_BYTES (or one with nested list lines) is long: the move's candidate. A moved entry
# leaves one pointer line whose gist is a verbatim excerpt of at most GIST_MAX characters; a gist
# with fewer than GIST_PLAIN_MIN characters of plain text once markdown, links and the label are
# stripped is a bare link, which says nothing where the decision was, so the move refuses it.
LONG_ENTRY_BYTES = 512
GIST_MAX = 160
GIST_PLAIN_MIN = 24
# Per-section budgets (bytes), warning-only like PHASE_MD_BUDGET, which still judges the total. A
# section not named here gets SECTION_BUDGET_DEFAULT; None = no budget of its own (Slices is
# generated; Doc impact is only in notebooks from before its retirement), though both still count to the total.
# `notebook_report` is the one reader: the index, slice finish, validate and next all print from it.
SECTION_BUDGETS = {"decisions": 12288, "operator questions": 8192, "notes for later slices": 6144,
                   "now": 2048, "objective": 2048, "slices": None, "doc impact": None}
SECTION_BUDGET_DEFAULT = 6144
SECTION_REMEDIES = {"operator questions": "collapse answered entries with --resolve OQ<n> --pointer <ref>",
                    "now": "rewrite it shorter with --replace"}
# Paged reads: a section or topic block over PAGE_BYTES prints one page at a time, whole entries
# only. Bytes are at least characters, so a page plus its header stays under the Bash tool's
# 30,000-character output limit and is never printed cut off.
PAGE_BYTES = 24 * 1024
# Execution streams (workspace v24; the default again since 0.36.0). A phase.json MAY carry an
# optional `execution` block. `mode: "parallel"` = the phase runs on its own branch +
# worktree, stamped by `worktree start` -- which do-whole-phase runs before a phase's first
# slice unless the operator keeps the phase on this checkout. No block = the phase runs on the
# default stream (a planned phase not yet started, or one the operator kept here).
# `mode: "default"` = a LEGACY pin written by v42's (since retired) skip command and `phase new --on-main`,
# when the worktree was the default and staying on main needed saying. Nothing new is ever stamped with it -- but `phase_execution` still returns
# None for it, so a pinned phase IS a default-stream phase everywhere, and `worktree start`
# still refuses one rather than silently overriding an old deliberate pin.
# See `phase_execution` / `phase_pinned`.
EXECUTION_MODES = {"parallel"}
PINNED_MODE = "default"
# The default worktree home. Nested under the repo so Claude Code's EnterWorktree can enter it
# from anywhere (it accepts `.claude/worktrees/` paths even from inside another worktree), and
# excluded through the repo's own info/exclude so the default checkout never sees it.
WORKTREES_DIR = ".claude/worktrees"
# What the stamp commit carries besides the phase folder: the generated works/ files that
# `rebuild_index_and_state` rewrites, plus the event log. Nothing else on the tree enters it.
STAMP_WORKS_FILES = ("works/state.json", "works/index.json", "works/backlog.md", "works/agenda.md", "works/events.jsonl")
# A default-stream phase in any of these states means main is mid-flight, so a phase
# branch may not be merged into it yet (the quiet-point gate, `worktree gate`).
BUSY_PHASE_STATUSES = ("in_progress", "in_review", "pending", "blocked")
# The quiet point's checked exemption (v86, §9.2): a branch whose diff since its merge-base with the
# default side touches only its own phase folder, the STAMP_WORKS_FILES, or paths ADDED under one of
# these folders (an agenda item or an entry added on the branch: a new minted-id folder or entry file
# cannot conflict) cannot collide with in-flight default-stream work, so `worktree gate` drops the
# busy-default-stream reason for it.
# The agenda across streams (P66): item folders are real truth, merged by git; a phase worktree may add,
# change or delete items like any checkout. Only an ADDED item is exempt here: a changed or deleted existing
# item keeps the busy reason and the gate names its path. At the merge the same item changed on both sides
# (or changed on one, deleted on the other) is an ordinary git conflict in its agenda.json, resolved by taking
# one side; two Open items left with one `order` are tolerated (the listing breaks the tie by id, and the next
# agenda-move renumbers). Links are written only into this stream's own phases (`agenda_phase_elsewhere`):
# this checkout's copy of another stream's phase.json is frozen at the stamp, and rewriting it would collide
# with that stream's own writes; agenda-delete leaves such a link (validate then warns of it, dangling).
GATE_EXEMPT_ADDED_PREFIXES = ("works/agenda/",)
# Regenerated from works/phases/** by `worktree merge-finish`; never merged by hand (see .gitattributes).
# docs/current/*.md are plain files agents edit, so they are not among them.
GENERATED_FILES = ("works/state.json", "works/index.json", "works/backlog.md", "works/agenda.md")
# Generated files an older engine wrote where this one writes none: the rebuild removes each one it finds (0.8.0 moved
# both dashboards from the workspace root into works/; 0.6.0 to 0.7.0 wrote them at the root), the sync never takes
# one for truth, and the quiet-point gate reads a branch that removes one like a change to a generated file.
RETIRED_GENERATED_FILES = ("backlog.md", "agenda.md")


def _main_host_checkout(host: Path) -> Path:
    """Nested only (P35): the MAIN host checkout, even when HOST_ROOT is a host worktree. The main
    checkout is the parent of the host's common git dir when that dir is a plain `.git`; anything
    else (no git, a submodule's `.git/modules/<name>`, a separate GIT_DIR) falls back to `host`."""
    try:
        proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              cwd=str(host), capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001 - git is optional; the host's own folder is the honest fallback
        return host
    common = Path(proc.stdout.strip()) if proc.returncode == 0 and proc.stdout.strip() else None
    if common is None or common.name != ".git":
        return host
    return common.parent


# Nested only: the main host checkout (P35), resolved once. HOST_ROOT itself on the default stream;
# inside a parallel set HOST_ROOT is the host worktree and this is still the main checkout. Its
# `.claude/agents` is where Claude Code reads the agents from (a phase worktree pair has no `.claude/`
# of its own, so `<host-wt>/.claude/agents` never exists), and the multi-repo registry's paths
# resolve against it (`nested_repo_path`, P40), never against HOST_ROOT.
MAIN_HOST = _main_host_checkout(HOST_ROOT) if HOST_ROOT is not None else None


def nested_repos() -> list:
    """P40: the multi-repo registry -- the marker's `repos` entries; `[]` when the key is absent or
    empty, at root, or when the marker is malformed (every command but validate refuses then). The
    install is multi-repo iff this is non-empty, and EVERY multi-repo branch is gated on it, so a
    single-repo nested or at-root install runs exactly today's code."""
    if NESTED is None or NESTED_PROBLEMS:
        return []
    repos = NESTED.get("repos")
    return list(repos) if isinstance(repos, list) else []


def nested_repo_path(repo: dict) -> Path:
    """P40: where a registry entry lives -- under the MAIN host checkout, never HOST_ROOT. Inside a
    parallel set HOST_ROOT is the host worktree, where a repo with no worktree in that set is simply
    absent; reading the registry there must not report it missing (S2 §17). The set side
    (`HOST_ROOT / path`, a repo's worktree in the set) belongs to the parallel commands."""
    return (MAIN_HOST or HOST_ROOT) / repo["path"]


# The project facts (0.14.0): in a linked checkout the marker's `commit_convention`, `repos`, `pr_rules`, (P144)
# `components` and (P155) `fast_checks` (what every
# checkout of the project shares) are mirrored to works/project.json, a truth file sikstack holds, so a second checkout
# (a worktree phase's own, or another machine's) starts with the conventions the operator confirmed once. Every command
# that writes those keys writes the file too (project_facts_mirror), and the begin step folds sikstack's copy back into
# the local marker after its pull (project_facts_fold), or writes the file from the marker when sikstack holds none yet
# and the marker has a fact to share (a confirmed convention, a registry, a PR rules record). `schema`, `host_root`,
# `renames`, `installed` and `converted_from` stay per checkout. Local mode neither reads nor writes the file.
PROJECT_FACTS_REL = "works/project.json"
PROJECT_FACT_KEYS = ("commit_convention", "repos", "pr_rules", "components", "fast_checks")


def project_facts(marker: dict) -> dict:
    return {"schema": 1, **{key: marker.get(key) for key in PROJECT_FACT_KEYS}}


def _project_facts_worth(marker: dict) -> bool:
    conv = marker.get("commit_convention")
    return bool((isinstance(conv, dict) and conv.get("confirmed") is True) or marker.get("repos") or marker.get("pr_rules")
                or marker.get("components") or marker.get("fast_checks"))


def _git_work_tree_root(path: Path) -> bool:
    """True when `path` is the root of its own git work tree. `git -C` on a plain directory walks up
    and answers for the enclosing repo (the host), so `--show-toplevel` must be `path` itself."""
    if not path.is_dir():
        return False
    try:
        proc = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(path), capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001 - no git: nothing is a work tree root
        return False
    top = proc.stdout.strip()
    return proc.returncode == 0 and bool(top) and Path(top).resolve() == path.resolve()


def now_iso() -> str:
    """The engine's one stamp: local time to the second with its offset (`2026-11-17T15:40:24+09:00`). A zone
    whose offset is not whole minutes (a POSIX TZ such as `XXX-09:00:30`) would write `+09:00:30`, outside the
    agenda's stamp form (AGENDA_STAMP_FORM), so the same instant is written in UTC (`+00:00`) instead."""
    now = datetime.now().astimezone().replace(microsecond=0)
    offset = now.utcoffset()
    if offset is not None and offset.total_seconds() % 60:
        now = now.astimezone(timezone.utc)
    return now.isoformat()


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def slugify(value: str, fallback: str = "item") -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", value.strip().lower()).strip("_")
    return slug or fallback


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
