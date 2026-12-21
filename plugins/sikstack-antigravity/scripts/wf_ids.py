"""The event log (`append_event`, `all_events`), phase and slice listing, the id order and id minting."""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
from datetime import datetime, timezone

from wf_store import HOST_ROOT, NESTED, NESTED_PROBLEMS, ROOT, WORKFLOW_CMD
from wf_model import (
    ACTIVE, AGENDA, ARCHIVE_FOLDER_ID_RE, ARCHIVED, EXECUTION_MODES, ID_MODE_WORDS, ID_TAIL_LENGTH, ID_TAIL_LETTERS,
    ID_TOKEN_ALPHABET, ID_TOKEN_PATTERN, nested_repos, now_iso, NUMBERED_ID_RE, PINNED_MODE, read_json, TASKS, WORKS,
)
from wf_stamp import _cloud_undo_note, engine_mutation
import wf_stamp  # its _CLOUD_UNDO: rebound at run time, read here as wf_stamp.<name>


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cold": (
        'archived_base_dirs',
    ),
}


# The event log: `append_event` is its one writer, `all_events()` its one reader (works/events.jsonl).
def append_event(event_type: str, **payload: object) -> None:
    event = {"ts": now_iso(), "type": event_type, **payload}
    path = WORKS / "events.jsonl"
    engine_mutation(path)
    if wf_stamp._CLOUD_UNDO is not None:
        _cloud_undo_note(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def _read_events(path: Path) -> tuple:
    """(events, skipped) of one JSONL event file: a line that is not JSON counts as skipped, a JSON value that
    is not an object is dropped silently (the meter's long-standing reading)."""
    events, skipped = [], 0
    if not path.exists():
        return events, skipped
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            skipped += 1
            continue
        if isinstance(obj, dict):
            events.append(obj)
    return events, skipped


def all_events(counts=None) -> list:
    """The whole event log, works/events.jsonl in file order. `counts["skipped"]` gets the number of
    unreadable lines."""
    events, skipped = _read_events(WORKS / "events.jsonl")
    if counts is not None:
        counts["skipped"] = skipped
    return events


def _meter_ts(value) -> "float | None":
    """An ISO-8601 timestamp (transcripts write `...Z`, events `+09:00`) as epoch seconds, else None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value).timestamp()
    except ValueError:
        return None


def head_commit() -> str:
    """The current HEAD sha, or "" where git cannot answer -- the provenance half of a doc's
    last-updated marker.

    Best effort and NEVER fatal: the engine has to keep working in a tarball copy, a fresh
    unpushed install or any checkout without git, so every failure (missing binary, not a repo,
    an empty repo with no commit yet, a timeout) records nothing instead of raising. Honest
    semantics: this is the commit the version was *created at* -- the version file itself lands
    in a later commit -- so the sha is provenance, while `created_at` and `source` are the
    staleness keys a reader actually judges by.

    Nested install: the HOST's HEAD -- the product state the doc describes -- never the nested
    repo's, which only holds workflow state. The same helper stamps a nested phase's host anchors.
    """
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(HOST_ROOT or ROOT), capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001 - git is optional; a doc version must still be writable without it
        return ""
    sha = proc.stdout.strip()
    return sha if proc.returncode == 0 and re.fullmatch(r"[0-9a-f]{7,40}", sha) else ""


def h2_sections(text: str) -> list:
    """`(heading, bytes)` for every `## ` section of a markdown document, biggest-unit-first order.

    A section runs from its heading to the next `## `, so deeper headings count as its body -- that
    is the unit a reader actually reads. Fenced blocks are skipped (a `## ` inside a shell example
    is a comment, not a heading), and the size is bytes, because bytes are what the reader pays.
    """
    lines = text.split("\n")
    fenced, starts = False, []
    for i, line in enumerate(lines):
        if line.startswith("```") or line.startswith("~~~"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            starts.append(i)
    out = []
    for j, i in enumerate(starts):
        end = starts[j + 1] if j + 1 < len(starts) else len(lines)
        out.append((lines[i].strip(), len("\n".join(lines[i:end]).encode("utf-8"))))
    return out


def _created_sort_stamp(created_at) -> str:
    """A `created_at` as a string that sorts by time across machines in different zones (UTC), or
    the value as written when it is not an ISO time; "" when absent."""
    if not created_at:
        return ""
    try:
        return datetime.fromisoformat(str(created_at)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError, OverflowError):  # OverflowError: an instant past the years 0001-9999 in UTC
        return str(created_at)


def id_sort_key(value, created_at=None) -> tuple:
    """The ONE order of phase (and, for agenda-fold, deferred) ids in a listing: numbered ids first, tailed or not, by number
    and then tail -- `(0, n, tail or "")`, so `P46` before `P46-k2` before `P46-x4` and an all-numeric
    list sorts exactly as v72 sorted it -- then v73's minted tokens, by creation time and then token --
    `(1, created_at, token)`; an id of neither shape sorts last, as written. Deterministic: a numbered
    id reads no record. Phases still SELECT by `order`; this key lists them, and breaks a tie in `order`."""
    text = str(value)
    numeric = NUMBERED_ID_RE.fullmatch(text)
    if numeric:
        return (0, int(numeric.group(1)), numeric.group(2) or "")
    token = re.fullmatch(rf"[PD]-({ID_TOKEN_PATTERN})", text)
    if token:
        return (1, _created_sort_stamp(created_at), token.group(1))
    return (2, "", text)


def phase_dirs() -> list:
    """The active phase folders in selection order: by `order`, a tie broken by `id_sort_key` (two
    branches that each created a phase give both the same next order; the merge must still select
    the same phase on every machine, never in directory-listing order)."""
    if not ACTIVE.exists():
        return []
    found = []
    for p in ACTIVE.iterdir():
        if p.is_dir() and (p / "phase.json").exists():
            data = read_json(p / "phase.json")
            found.append(((data.get("order", 999999), id_sort_key(data.get("id", p.name), data.get("created_at"))), p))
    return [p for _key, p in sorted(found, key=lambda item: item[0])]


def slice_dirs(phase_dir: Path) -> list:
    slices = phase_dir / "slices"
    if not slices.exists():
        return []
    return sorted([p for p in slices.iterdir() if p.is_dir() and (p / "slice.json").exists()], key=lambda p: read_json(p / "slice.json").get("order", 999999))


def all_active_phases() -> list:
    phases = []
    for pdir in phase_dirs():
        data = read_json(pdir / "phase.json")
        data["path"] = str(pdir.relative_to(ROOT))
        data["slices"] = []
        for sdir in slice_dirs(pdir):
            sdata = read_json(sdir / "slice.json")
            sdata["path"] = str(sdir.relative_to(ROOT))
            data["slices"].append(sdata)
        phases.append(data)
    return phases


def clean_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        if "slice_id" in value:
            value = value.get("slice_id") or value
        elif "id" in value:
            value = value.get("id") or value
        else:
            value = json.dumps(value, ensure_ascii=False)
    return str(value).replace("|", "\\|").replace("\n", " ")


def status_box(status: object) -> str:
    """Dashboard checkbox glyph: done -> x, dropped (a slice closed without landing) -> -, pending (waiting on
    operator) -> ~, ready (plan approved) -> r, else blank."""
    return ("x" if status == "done" else "-" if status == "dropped" else "~" if status == "pending"
            else "r" if status == "ready" else " ")


def phase_execution(data) -> dict:
    """The phase's parallel-execution block, or None when it belongs to the default stream.

    Shape (all fields optional in the file, absence of the whole block = today's behavior):

        "execution": {
          "mode": "parallel",              # "parallel" = own stream; "default" (pinned, v42) and anything else = default stream
          "branch": "phase/P13-some-slug", # required when parallel; the stream key
          "worktree": "/path or null"      # informational (null on a plain clone)
        }

    An older install's `consolidation` key in the block (the retired doc debt) is ignored.

    A nested install (P35) adds the host half of the worktree pair: `host_worktree`, `host_branch`,
    `host_base`, `host_base_sha`, `host_branch_created` and `base_branch`; there `worktree` is the
    NESTED worktree (`<host_worktree>/workflow`). See `_nested_execution_problems`.

    Read the block only through this helper so every caller agrees on what "parallel" means.
    """
    if not isinstance(data, dict):
        return None
    execution = data.get("execution")
    if not isinstance(execution, dict) or execution.get("mode") not in EXECUTION_MODES:
        return None
    return execution


def phase_in_flight(data) -> bool:
    """True when a phase is stamped for its own worktree and is still running there (P35.S7, closes D57).

    It has a parallel execution block (`phase_execution`) AND either still holds a worktree
    (`execution.worktree` is not null: running, or merged but not yet torn down) or has not reached
    `done`. A stamped phase that is `done` with its worktree torn down is history: it is not in
    flight, so `## Streams` and `next`'s `parallel_phases_elsewhere` skip it. Accepts a phase record
    or a `works/index.json` entry; both carry `status` and `execution`.
    """
    execution = phase_execution(data)
    if not execution:
        return False
    return execution.get("worktree") is not None or data.get("status") != "done"


NESTED_EXECUTION_HOST_KEYS = ("host_worktree", "host_branch", "host_base", "host_base_sha", "host_branch_created")
HOST_DETACHED = object()  # v86: the ## Streams Host branch cell of a detached host worktree (never a branch name)


def _host_branch_cell(execution: dict):
    """The Host branch cell's value: the stamped branch, `HOST_DETACHED` for a detached
    host worktree (`host_branch` stamped null beside the other host keys, v86), else None (`-`)."""
    if execution.get("host_branch"):
        return execution["host_branch"]
    if "host_branch" in execution and "host_worktree" in execution:
        return HOST_DETACHED
    return None


def _nested_execution_problems(phase_id: str, execution: dict) -> list:
    """`validate`'s checks on the host half of a parallel execution block (P35), [] when sound.

    A nested `worktree start` stamps five host keys -- `host_worktree` (the host worktree; null once
    torn down), `host_branch`, `host_base` (the ref as resolved), `host_base_sha`, `host_branch_created`
    -- plus `base_branch` (the nested repo's branch at start). The five appear together, and only in a
    nested install; `base_branch` comes with them there, and is otherwise only type-checked (a root
    stamp of it is additive). `worktree` is the nested worktree: `<host_worktree>/<workflow>` while
    both are set. A block without any of them (every at-root block, and a legacy one) is untouched.
    v86 (§9.4): `host_branch` may be null -- a DETACHED host worktree (cut by an engine before 0.10.0 for an old phase kind) -- and then
    `host_branch_created` must be false and the block carries no `repos` (a set needs a host branch)."""
    problems = []
    present = [k for k in NESTED_EXECUTION_HOST_KEYS if k in execution]
    if "base_branch" in execution:
        value = execution.get("base_branch")
        if value is not None and not (isinstance(value, str) and value.strip()):
            problems.append(f"phase {phase_id} has invalid execution.base_branch {value!r}; expected the nested repo's branch name or null")
    if not present:
        return problems
    if NESTED is None:
        problems.append(f"phase {phase_id} has nested-only execution keys ({', '.join(present)}) in an at-root install; they are written only by a nested worktree start")
        return problems
    missing = [k for k in (*NESTED_EXECUTION_HOST_KEYS, "base_branch") if k not in execution]
    if missing:
        problems.append(f"phase {phase_id} has a partial nested execution block: missing {', '.join(missing)} (worktree start writes all six together)")
    for key in ("host_branch", "host_base"):
        value = execution.get(key)
        if key == "host_branch" and value is None:
            continue  # v86: a detached host worktree; its consistency is checked below
        if key in execution and not (isinstance(value, str) and value.strip()):
            problems.append(f"phase {phase_id} has invalid execution.{key} {value!r}"
                            + ("; expected a non-empty string, or null for a detached host worktree" if key == "host_branch" else "; expected a non-empty string"))
    if "host_branch" in execution and execution.get("host_branch") is None:
        if execution.get("host_branch_created") is not False:
            problems.append(f"phase {phase_id} has execution.host_branch null (a detached host worktree) but host_branch_created "
                            f"{execution.get('host_branch_created')!r}; a detached host worktree creates no branch, so it must be false")
        if "repos" in execution:
            problems.append(f"phase {phase_id} has execution.host_branch null (a detached host worktree) with execution.repos; "
                            f"a worktree set needs a host branch (worktree start --host-branch)")
    sha = execution.get("host_base_sha")
    if "host_base_sha" in execution and not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{7,64}", sha)):
        problems.append(f"phase {phase_id} has invalid execution.host_base_sha {sha!r}; expected a host commit sha")
    created = execution.get("host_branch_created")
    if "host_branch_created" in execution and not isinstance(created, bool):
        problems.append(f"phase {phase_id} has invalid execution.host_branch_created {created!r}; expected true or false")
    host_wt = execution.get("host_worktree")
    if host_wt is not None and not isinstance(host_wt, str):
        problems.append(f"phase {phase_id} has invalid execution.host_worktree {host_wt!r}; expected a path string or null")
    worktree = execution.get("worktree")
    if isinstance(host_wt, str) and isinstance(worktree, str) and HOST_ROOT is not None:
        expected = os.path.normpath(os.path.join(host_wt, os.path.relpath(ROOT, HOST_ROOT)))
        if os.path.normpath(worktree) != expected:
            problems.append(f"phase {phase_id} has execution.worktree {worktree!r}, but the nested worktree of host_worktree {host_wt!r} is {expected!r}")
    return problems


SET_REPO_KEYS = ("worktree", "branch", "base", "base_sha", "branch_created")


def _nested_execution_repo_problems(phase_id: str, execution: dict, errors: list, warnings: list) -> None:
    """`validate`'s checks on a worktree set's repo half (P40.S6, S2 §18): `execution.repos.<name> =
    {worktree, branch, base, base_sha, branch_created}`, written by `worktree start --repo` on a
    multi-repo host only. Called only when the key is present, so every single-repo and at-root block
    reads exactly as before. A stamped name the registry no longer lists is a warning (history stays
    readable); everything else is an error. Registry paths come from the marker, never the disk."""
    repos = execution.get("repos")
    if NESTED is None:
        errors.append(f"phase {phase_id} has execution.repos in an at-root install; it is written only by worktree start --repo on a multi-repo host")
        return
    if not NESTED_PROBLEMS and not nested_repos():
        errors.append(f"phase {phase_id} has execution.repos in a single-repo nested install; it is written only by worktree start --repo on a multi-repo host")
        return
    if not isinstance(repos, dict):
        errors.append(f"phase {phase_id} has a non-object execution.repos {repos!r}; expected {{<repo name>: {{{', '.join(SET_REPO_KEYS)}}}}}")
        return
    registry = {r.get("name"): r for r in nested_repos() if isinstance(r, dict)}
    host_wt = execution.get("host_worktree")
    for name, value in repos.items():
        label = f"phase {phase_id} execution.repos.{name}"
        if not isinstance(value, dict):
            errors.append(f"{label} is {value!r}; expected an object with {', '.join(SET_REPO_KEYS)}")
            continue
        missing = [k for k in SET_REPO_KEYS if k not in value]
        if missing:
            errors.append(f"{label} is missing {', '.join(missing)} (worktree start writes all five together)")
        for key in ("branch", "base"):
            v = value.get(key)
            if key in value and not (isinstance(v, str) and v.strip()):
                errors.append(f"{label}.{key} is {v!r}; expected a non-empty string")
        sha = value.get("base_sha")
        if "base_sha" in value and not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{7,64}", sha)):
            errors.append(f"{label}.base_sha is {sha!r}; expected a commit sha in {name}")
        created = value.get("branch_created")
        if "branch_created" in value and not isinstance(created, bool):
            errors.append(f"{label}.branch_created is {created!r}; expected true or false")
        wt = value.get("worktree")
        if wt is not None and not isinstance(wt, str):
            errors.append(f"{label}.worktree is {wt!r}; expected a path string or null")
        elif isinstance(wt, str) and host_wt is None:
            errors.append(f"{label}.worktree is {wt!r} while execution.host_worktree is null; a repo worktree lives inside the host worktree (null it once torn down)")
        if name not in registry:
            if registry:
                warnings.append(f"{label}: no registered repo is named {name} -- kept as history (re-register it with: {WORKFLOW_CMD} repo add <path> --name {name})")
            continue
        if isinstance(wt, str) and isinstance(host_wt, str):
            expected = os.path.normpath(os.path.join(host_wt, registry[name]["path"]))
            if os.path.normpath(wt) != expected:
                errors.append(f"{label}.worktree is {wt!r}, but {name}'s worktree in host_worktree {host_wt!r} is {expected!r} (its registry path)")


def phase_pinned(data) -> bool:
    """True when the phase carries v42's legacy pin (`execution.mode == "default"`).

    Since v43 the default stream is the default, so nothing writes this block any more
    (`phase new --on-main` is a no-op). It is still honoured where it
    exists: `worktree start` refuses a pinned phase rather than overriding a deliberate pin,
    and the hints skip it. Everything else treats it exactly like a phase with no block,
    because `phase_execution` returns None for it."""
    execution = data.get("execution") if isinstance(data, dict) else None
    return isinstance(execution, dict) and execution.get("mode") == PINNED_MODE


def archived_phase_ids() -> set:
    """Every phase id archived/ holds, from each folder's `archive_manifest.json` `phase_id`, its
    `phase.json` `id` and the `_<id>_` in the folder name (`_archive_one` writes all three): an archived
    id is spent. An unreadable entry gives what still reads, never an error. A linked checkout adds the folder
    names sikstack holds (`archived_base_dirs`: the base's paths, no request), so an evicted archive stays spent."""
    ids = set()
    for name in archived_base_dirs():
        match = ARCHIVE_FOLDER_ID_RE.search(name)
        if match:
            ids.add(match.group(1))
    for adir in (ARCHIVED.iterdir() if ARCHIVED.is_dir() else []):
        if not adir.is_dir():
            continue
        for name, key in (("archive_manifest.json", "phase_id"), ("phase.json", "id")):
            try:
                value = read_json(adir / name).get(key) if (adir / name).is_file() else None
            except Exception:  # noqa: BLE001 - an unreadable archive entry is skipped, never fatal
                value = None
            if isinstance(value, str) and value:
                ids.add(value)
        match = ARCHIVE_FOLDER_ID_RE.search(adir.name)
        if match:
            ids.add(match.group(1))
    return ids


def _id_token(value):
    """The lowercase token of a v73 `P-`/`D-` id, any case, or None for any other shape (a numbered id,
    tailed or not, has no token)."""
    match = re.fullmatch(r"[PDpd]-([0-9A-Za-z]+)", str(value))
    return match.group(1).lower() if match else None


def visible_phase_ids() -> set:
    """Every phase id this workspace can see: each active folder's name and its `phase.json` id, and every
    archived id (`archived_phase_ids`: an archived id is spent)."""
    ids = set(archived_phase_ids())
    for pdir in (ACTIVE.iterdir() if ACTIVE.is_dir() else []):
        if pdir.is_dir():
            ids.add(pdir.name)
            try:
                ids.add(str(read_json(pdir / "phase.json").get("id", "")))
            except Exception:  # noqa: BLE001 - an unreadable phase.json still has its folder name
                pass
    ids.discard("")
    return ids


def agenda_folder_ids() -> set:
    """Every agenda item id with a folder under works/agenda/ (the folder name is the id)."""
    return {d.name for d in AGENDA.iterdir() if d.is_dir()} if AGENDA.is_dir() else set()


def task_file_ids() -> set:
    """Every task id with a file under works/tasks/ (the file name, less `.json`, is the id)."""
    return {f.name[:-5] for f in TASKS.iterdir() if f.is_file() and f.name.endswith(".json")} if TASKS.is_dir() else set()


def visible_ids(prefix: str) -> set:
    """The ids of one kind this workspace can see: phases (`P`, `visible_phase_ids`), agenda items (`A`, every
    folder under works/agenda/) or tasks (`T`, every file under works/tasks/)."""
    return visible_phase_ids() if prefix == "P" else task_file_ids() if prefix == "T" else agenda_folder_ids()


def visible_id_tokens() -> set:
    """The v73 tokens of every phase id this workspace can see. It guards only an explicit v73-shape id
    (`--phase P-7kq2`): the mint draws no token."""
    return {tok for tok in (_id_token(i) for i in visible_phase_ids()) if tok}


def id_token_refusal(token: str, taken=None):
    """Why `token` cannot be an explicit v73-shape id's token, or None: all digits (it would read as a
    number), a mode word (`gate`, `plan`), a `p`/`d` and three digits (typed bare it would read as the old
    `P123` / `D123`), or a token some visible phase id already has."""
    token = token.lower()
    if token.isdigit():
        return f"its token {token} is all digits, which reads as a number"
    if token in ID_MODE_WORDS:
        return f"its token {token} is a mode word"
    if re.fullmatch(r"[pd][0-9]{3}", token):
        return f"its token {token}, typed bare, would read as the old id {token.upper()}"
    if token in (visible_id_tokens() if taken is None else taken):
        return f"its token {token} is already the token of a phase id this workspace holds"
    return None


def id_number(value):
    """`(n, tail)` of a numbered id of either prefix (`P46` -> `(46, None)`, `D92-x4` -> `(92, "x4")`), or
    None for any other shape (a v73 token, an odd name)."""
    match = NUMBERED_ID_RE.fullmatch(str(value))
    return (int(match.group(1)), match.group(2)) if match else None


def next_id_number(prefix: str, visible=None) -> int:
    """1 + the highest number of every visible numbered id of this kind, untailed (`P45`) and tailed
    (`P45-m9`) alike (`visible_ids`: phases active and archived, or agenda items);
    v73 tokens carry no number and are ignored. An empty workspace gives 1."""
    numbers = [id_number(i)[0] for i in (visible_ids(prefix) if visible is None else visible)
               if str(i).startswith(prefix) and id_number(i)]
    return max(numbers, default=0) + 1


def draw_id_tail() -> str:
    """Two symbols of `ID_TOKEN_ALPHABET`, drawn with `secrets` until one is a letter (never all digits)."""
    while True:
        tail = "".join(secrets.choice(ID_TOKEN_ALPHABET) for _ in range(ID_TAIL_LENGTH))
        if any(c in ID_TAIL_LETTERS for c in tail):
            return tail


def mint_id(prefix: str) -> str:
    """A new `<prefix><n>-<tail>` id (prefix `P`, `A` or `T`): `next_id_number` and a tail re-drawn while the
    full id is visible. Nothing else allocates a phase or agenda id. Two branches that each mint draw
    the same number; the tail keeps them apart, and a same-tail pair (1 in 924) is a git add/add conflict at
    merge. An agenda number is spent by nothing: a deleted item's folder is gone, so its number may be drawn
    again, with a new tail (delete the highest item and the next mint reuses its number). No tombstone is
    kept; the `agenda_deleted` event in works/events.jsonl is the record of the old id."""
    visible = visible_ids(prefix)
    number = next_id_number(prefix, visible)
    for _ in range(10000):
        candidate = f"{prefix}{number}-{draw_id_tail()}"
        if candidate not in visible:
            return candidate
    raise SystemExit(f"could not mint a free {prefix}{number}- id: every tail is taken")


def mint_phase_id() -> str:
    """`P<n>-<tail>`: `phase new` without `--phase`, and phase rotate's docs-phase proposal. It supersedes v73's `P-<token>`, which no one could say."""
    return mint_id("P")
