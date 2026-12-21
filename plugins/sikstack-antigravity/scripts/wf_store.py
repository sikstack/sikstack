"""The engine's store, its lowest layer: where the state is (the finder: ROOT, found at import, or exit 2 with one
line), the engine and plugin paths, the nested marker's schema and checks, and `shown`. It imports no other engine
module; the store's other parts sit above it, each importing only the parts below it (wf_model, wf_stamp, wf_ids,
wf_gitio, wf_select, wf_notebook, wf_streams, wf_section, wf_validate, wf_phases, wf_review, wf_card, wf_next), and
what a part calls in a module above it is listed in its SEAMS and bound by the entry (workflow.py)."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path


# Where the state is. The engine's modules sit flat beside its entry, ENGINE, inside the sikstack plugin. ROOT is the
# workspace this run reads and writes: a repo's `.sikstack/` folder (its own git repo), found once, the way git finds
# `.git/`: (1) the folder SIKSTACK_ROOT names (the `.sikstack/` itself, or the folder that holds one); else (2) the
# nearest `.sikstack/` walking up from the current directory. None: one line naming `sikstack init`, exit 2, nothing
# written. The engine's own folder is never a candidate (the plugin ships `templates/`, never a `.sikstack/`), and an
# old `workflow/.agentic-nested.json` install met on the way up gets one line pointing at `sikstack migrate`; nothing
# else of the old layout is read.
ENGINE = Path(__file__).resolve().parent / "workflow.py"
PLUGIN_ROOT = ENGINE.parent.parent
STATE_DIR = ".sikstack"
ROOT_ENV = "SIKSTACK_ROOT"
OLD_MARKER = Path("workflow") / ".agentic-nested.json"  # the pre-plugin nested install's marker: never read here
NO_WORKSPACE = "no sikstack workspace found from {cwd}: run `sikstack init` in the repo (or set SIKSTACK_ROOT)"
OLD_WORKSPACE = ("{where} holds an old workflow/ install, which sikstack does not read: run `sikstack migrate` there "
                 "to move it into .sikstack/")


def _walk_to_state(start: Path):
    """(state, folder) for the nearest folder from `start` up that holds a `.sikstack/` directory -- the state is
    that `.sikstack/`, the folder the repo (or multi-repo host) it belongs to -- or None. A folder met first that holds
    only an old `workflow/.agentic-nested.json` returns ("old", folder)."""
    for d in (start, *start.parents):
        if (d / STATE_DIR).is_dir():
            return d / STATE_DIR, d
        if (d / OLD_MARKER).is_file():
            return "old", d
    return None


def find_root() -> Path:
    named = os.environ.get(ROOT_ENV, "").strip()
    if named:
        folder = Path(named).expanduser().resolve()
        state = folder if folder.name == STATE_DIR else folder / STATE_DIR
        if not state.is_dir():
            print(f"{ROOT_ENV}={named} names no {STATE_DIR}/ folder; run `sikstack init` there", file=sys.stderr)
            raise SystemExit(2)
        return state
    cwd = Path.cwd().resolve()
    found = _walk_to_state(cwd)
    if found is None:
        print(NO_WORKSPACE.format(cwd=cwd), file=sys.stderr)
        raise SystemExit(2)
    if found[0] == "old":
        print(OLD_WORKSPACE.format(where=found[1]), file=sys.stderr)
        raise SystemExit(2)
    return found[0]


ROOT = find_root()
# Nested personal install (P28). The marker `.agentic-nested.json` beside `scripts/` says the engine and all
# workflow state live in a nested repo (`<host>/workflow`, ROOT) inside a host repo the operator does
# not own (HOST_ROOT): product code, git history for phase scope, and `.claude/agents` are the
# host's, while works/, docs/, executors.toml and the templates stay under ROOT. EVERY nested
# branch below is gated on that marker: with no `.agentic-nested.json`, NESTED is None, HOST_ROOT is None and
# behaviour and output are byte-for-byte the at-root engine's. A marker that exists but is malformed
# is never read as at-root mode -- `validate` reports it as an error and every other command refuses
# (see `main`). The installer writes the marker; this file owns its schema (NESTED_* below).
NESTED_MARKER = ".agentic-nested.json"
NESTED_SCHEMA = 1
NESTED_KEYS = ("schema", "host_root", "commit_convention", "renames")
NESTED_CONVENTION_KEYS = ("inferred", "confirmed", "text", "coauthor_trailers")
NESTED_TRAILERS = ("allowed", "forbidden", "unknown")
NESTED_RENAME_KINDS = ("skills", "agents")
# Optional, but strict when present: the installer's record of which host-side skill directories
# and agent files are the workspace's own (so `--update --nested` never mistakes them for a clash),
# (P40) `repos`, the multi-repo host's registry of its product repos, and (P51) `pr_rules`, the operator's
# decided team-rule conflicts for PRs (`load_pr_rules`; validate checks it as an error, never a marker problem,
# so a malformed record never stops the other commands), and (P144) `components`, each repo's confirmed components
# (wf_components; checked the same way: an error, never a marker problem), and (P155) `fast_checks`, each repo's fast
# check (wf_repos.fast_checks_problems; the same way).
NESTED_OPTIONAL_KEYS = ("installed", "repos", "pr_rules", "components", "fast_checks")
# P40: one registry entry per product repo of a multi-repo host (a host that tracks nothing and
# holds its repos at depth 1). The install is multi-repo iff `repos` is a non-empty list
# (`nested_repos()`); without it every code path is the single-repo nested one, byte-for-byte.
# `commit_convention` is the top-level four-key object or null (= inherit the host-level one);
# `rules` lists the repo's own rules files (AGENTS.md, CLAUDE.md, .agents/skills/*/SKILL.md), repo-relative.
NESTED_REPO_KEYS = ("name", "path", "default_branch", "commit_convention", "rules")
NESTED_REPO_NAME = re.compile(r"[A-Za-z0-9._-]+")
# P40.S10: `converted_from`, which the installer's `--to-multi-repo <repo>` appends to: one entry per
# per-repo nested install converted into this multi-repo host, `{"repo", "old_nested", "at"}` (strings:
# the repo's name, its old `<repo>/workflow`, the date). A known field, but lenient: nothing in the
# engine reads it (the installer renders its CLAUDE.local.md line), so a malformed value is a validate
# WARNING, never an error that would stop every command.
NESTED_NOTE_KEYS = ("converted_from",)
NESTED_CONVERTED_KEYS = ("repo", "old_nested", "at")
# P35: a nested phase worktree is a pair, and its host half needs a branch the operator names.
NESTED_HOST_BRANCH_REQUIRED = (
    "worktree start in a nested install needs --host-branch <name>: the host repo's branch for this phase's product commits, "
    "named by the host's own convention for branches (see repo convention), with no workspace phase/slice IDs in it; "
    "an existing branch is reused when no host worktree has it checked out -- nothing was written")
# v86 (§9.4): a worktree SET's repos ride beside a host BRANCH.
NESTED_SET_NEEDS_HOST_BRANCH = (
    "--repo and --repo-base need --host-branch <name>: a worktree set's host half is a branch the operator names -- nothing was written")
# phase.json `host_anchors` (nested only): the host HEAD at phase new and at the passing review --
# phase scope's range in the host repo, whose commits the nested repo never sees. `review_base`
# (P40, optional) is written at the passing review only when the base rule resolved something other
# than `created` (a rebased branch); absent means `created`, so older phase.json files stay valid.
HOST_ANCHOR_KEYS = ("created", "review_pass", "review_base")
# phase.json `repo_anchors.<name>` (multi-repo host only, P40): each registered repo's HEAD and branch
# at phase new, and both ends of its range frozen at the passing review. Exactly these four keys.
REPO_ANCHOR_KEYS = ("created", "branch", "review_pass", "review_base")


def nested_marker_problems(data) -> list:
    """Every way a parsed `.agentic-nested.json` breaks schema 1 -- empty when it is well-formed.

        {"schema": 1,
         "host_root": "..",                       # relative to the engine root; the host repo's root
         "commit_convention": {"inferred": "<text>" | null, "confirmed": false,
                               "text": "<text>" | null, "coauthor_trailers": "allowed" | "forbidden" | "unknown"},
         "renames": {"skills": {"<original>": "<installed>"}, "agents": {"<original>": "<installed>"}},
         "installed": {"skills": ["<installed>", ...], "agents": ["<installed>", ...]},  # optional
         "repos": [{"name": "<name>", "path": "<host-relative dir>", "default_branch": "<branch>" | null,
                    "commit_convention": {<the four keys above>} | null, "rules": ["<repo-relative path>", ...]}]}  # optional

    A confirmed convention carries its text and a decided trailer rule; an installed name is a bare
    file/directory name. `installed` (written by the installer) lists the host-side skill directories
    and agent files that are the workspace's own; when present it has exactly those two lists of
    distinct bare names, and every renamed name appears in it. `repos` (P40, the multi-repo registry)
    is a list of objects with exactly NESTED_REPO_KEYS: a unique name, a unique normalized host-relative
    path that is neither the nested workspace nor under `.claude/` and stays under the host, and a
    `commit_convention` checked by the same rules as the top-level one (or null). Other unknown
    top-level keys are not problems (`validate` warns about them)."""
    if not isinstance(data, dict):
        return [f"{NESTED_MARKER} is not a JSON object"]
    problems = []
    missing = [k for k in NESTED_KEYS if k not in data]
    if missing:
        problems.append(f"missing field(s) {', '.join(missing)}")
    if "schema" in data and (data["schema"] is True or data["schema"] != NESTED_SCHEMA):
        problems.append(f"schema {data['schema']!r} is not {NESTED_SCHEMA}")
    if "host_root" in data:
        raw = data["host_root"]
        if not (isinstance(raw, str) and raw.strip()) or os.path.isabs(raw):
            problems.append(f"host_root {raw!r} must be a non-empty path relative to the engine root (normally \"..\")")
        else:
            host = (ROOT / raw).resolve()
            if not host.is_dir():
                problems.append(f"host_root {raw!r} resolves to {host}, which is not a directory")
            elif host == ROOT or host not in ROOT.parents:
                problems.append(f"host_root {raw!r} resolves to {host}, which does not contain the engine root {ROOT}")
    if "commit_convention" in data:
        problems.extend(_convention_problems(data["commit_convention"], "commit_convention"))
    if "renames" in data:
        renames = data["renames"]
        if not isinstance(renames, dict):
            problems.append("renames is not an object")
        else:
            for kind in NESTED_RENAME_KINDS:
                table = renames.get(kind)
                if not isinstance(table, dict):
                    problems.append(f"renames.{kind} must be an object mapping an original name to its installed name")
                    continue
                for original, installed in table.items():
                    if not (original and _bare_installed_name(installed)):
                        problems.append(f"renames.{kind}: {original!r} -> {installed!r} is not a bare installed name")
    if "installed" in data:
        inst = data["installed"]
        if not isinstance(inst, dict) or sorted(inst) != sorted(NESTED_RENAME_KINDS):
            problems.append(f"installed must be an object with exactly {' and '.join(NESTED_RENAME_KINDS)} (lists of installed names)")
        else:
            for kind in NESTED_RENAME_KINDS:
                names = inst[kind]
                if not isinstance(names, list):
                    problems.append(f"installed.{kind} must be a list of installed names")
                    continue
                bad = [n for n in names if not _bare_installed_name(n)]
                if bad:
                    problems.append(f"installed.{kind}: {', '.join(repr(n) for n in bad)} is not a bare installed name")
                elif len(set(names)) != len(names):
                    problems.append(f"installed.{kind} lists a name twice")
                table = data.get("renames", {}).get(kind) if isinstance(data.get("renames"), dict) else None
                if isinstance(table, dict) and not bad:
                    missing = sorted(v for v in table.values() if isinstance(v, str) and v not in names)
                    if missing:
                        problems.append(f"installed.{kind} does not list the renamed {', '.join(missing)}")
    if "repos" in data:
        problems.extend(_repos_problems(data["repos"], data.get("host_root")))
    return problems


def _converted_from_problems(raw) -> list:
    """Every way the marker's `converted_from` (P40.S10) breaks its shape: a list of objects with exactly
    the three string keys of NESTED_CONVERTED_KEYS. `validate` prints each one as a warning."""
    if not isinstance(raw, list):
        return [f"converted_from must be a list of objects with {', '.join(NESTED_CONVERTED_KEYS)} (strings)"]
    problems = []
    for i, entry in enumerate(raw):
        label = f"converted_from[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{label} is not an object")
            continue
        missing = [k for k in NESTED_CONVERTED_KEYS if k not in entry]
        unknown = sorted(str(k) for k in entry if k not in NESTED_CONVERTED_KEYS)
        if missing:
            problems.append(f"{label}: missing field(s) {', '.join(missing)}")
        if unknown:
            problems.append(f"{label}: unknown field(s) {', '.join(unknown)} (an entry has exactly {', '.join(NESTED_CONVERTED_KEYS)})")
        for key in NESTED_CONVERTED_KEYS:
            if key in entry and not (isinstance(entry[key], str) and entry[key].strip()):
                problems.append(f"{label}.{key} must be a non-empty string")
    return problems


def _convention_problems(conv, label: str) -> list:
    """Every way a `commit_convention` object breaks schema 1, each problem prefixed with `label`:
    the top-level one (`commit_convention`) and each registry entry's (`repos[<i>].commit_convention`)."""
    if not isinstance(conv, dict):
        return [f"{label} is not an object"]
    problems = []
    gone = [k for k in NESTED_CONVENTION_KEYS if k not in conv]
    if gone:
        problems.append(f"{label}: missing field(s) {', '.join(gone)}")
    for key in ("inferred", "text"):
        if key in conv and conv[key] is not None and not isinstance(conv[key], str):
            problems.append(f"{label}.{key} must be a string or null")
    if "confirmed" in conv and not isinstance(conv["confirmed"], bool):
        problems.append(f"{label}.confirmed must be true or false")
    if "coauthor_trailers" in conv and conv["coauthor_trailers"] not in NESTED_TRAILERS:
        problems.append(f"{label}.coauthor_trailers {conv['coauthor_trailers']!r} is not one of {', '.join(NESTED_TRAILERS)}")
    if conv.get("confirmed") is True:
        if not (isinstance(conv.get("text"), str) and conv["text"].strip()):
            problems.append(f"{label}: a confirmed convention records its text")
        if conv.get("coauthor_trailers") not in ("allowed", "forbidden"):
            problems.append(f"{label}: a confirmed convention records coauthor_trailers allowed or forbidden")
    return problems


def _repos_problems(repos, host_root) -> list:
    """Every way the marker's `repos` registry (P40) breaks its shape. `host_root` is the marker's own
    value: the nested-dir and stays-under-the-host rules read it, and are skipped when it is unusable
    (that is already a host_root problem). Structural only: whether each path is a git work tree
    root, hidden from the host and clean of workspace files is `validate`'s (`nested_repo_checks`)."""
    if not isinstance(repos, list):
        return [f"repos must be a list of objects with exactly {', '.join(NESTED_REPO_KEYS)}"]
    host = nested_dir = None
    if isinstance(host_root, str) and host_root.strip() and not os.path.isabs(host_root):
        candidate = (ROOT / host_root).resolve()
        if candidate.is_dir() and candidate != ROOT and candidate in ROOT.parents:
            host, nested_dir = candidate, Path(os.path.relpath(ROOT, candidate)).as_posix()
    problems, names, paths = [], set(), set()
    for i, repo in enumerate(repos):
        label = f"repos[{i}]"
        if not isinstance(repo, dict):
            problems.append(f"{label} is not an object")
            continue
        missing = [k for k in NESTED_REPO_KEYS if k not in repo]
        unknown = sorted(k for k in repo if k not in NESTED_REPO_KEYS)
        if missing:
            problems.append(f"{label}: missing field(s) {', '.join(missing)}")
        if unknown:
            problems.append(f"{label}: unknown field(s) {', '.join(unknown)} (a repo entry has exactly {', '.join(NESTED_REPO_KEYS)})")
        if "name" in repo:
            name = repo["name"]
            if not (isinstance(name, str) and NESTED_REPO_NAME.fullmatch(name)):
                problems.append(f"{label}.name {name!r} must match [A-Za-z0-9._-]+")
            elif name in names:
                problems.append(f"{label}.name {name!r} is listed twice")
            else:
                names.add(name)
        if "path" in repo:
            raw = repo["path"]
            bad = _repo_path_problem(raw, host, nested_dir)
            if bad:
                problems.append(f"{label}.path {raw!r} {bad}")
            elif raw in paths:
                problems.append(f"{label}.path {raw!r} is listed twice")
            else:
                paths.add(raw)
        branch = repo.get("default_branch")
        if branch is not None and not (isinstance(branch, str) and branch.strip() and branch == branch.strip()):
            problems.append(f"{label}.default_branch must be a branch name or null")
        if repo.get("commit_convention") is not None:
            problems.extend(_convention_problems(repo["commit_convention"], f"{label}.commit_convention"))
        if "rules" in repo and not (isinstance(repo["rules"], list) and all(isinstance(r, str) and r.strip() for r in repo["rules"])):
            problems.append(f"{label}.rules must be a list of repo-relative paths")
    return problems


def _repo_path_problem(raw, host, nested_dir):
    """Why a registry `path` is unusable, or None. A path is host-relative and normalized (no `.`,
    `..` or empty segment, no trailing `/`), never the nested workspace or a dir around it, never
    under `.claude/`, and -- when the host is known -- still under the host once symlinks resolve."""
    if not (isinstance(raw, str) and raw.strip()) or raw != raw.strip():
        return "must be a non-empty path relative to the host root"
    if os.path.isabs(raw) or "\\" in raw:
        return "must be relative to the host root, not absolute"
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return "must be a normalized path under the host root (no '.', '..' or empty segment, no trailing '/')"
    if parts[0] == ".claude":
        return "is under .claude/, which holds the workspace's own files"
    if nested_dir is not None:
        if raw == nested_dir or raw.startswith(nested_dir + "/"):
            return "is the nested workspace"
        if nested_dir.startswith(raw + "/"):
            return "contains the nested workspace"
    if host is not None:
        resolved = (host / raw).resolve()
        if host not in resolved.parents:
            return f"resolves to {resolved}, outside the host {host}"
    return None


def _bare_installed_name(name) -> bool:
    """A skill directory or agent file stem as installed in the host: one plain path segment."""
    return (isinstance(name, str) and bool(name.strip()) and name == name.strip()
            and "/" not in name and "\\" not in name and not name.startswith("."))


def _load_nested() -> tuple:
    """(marker, problems). A `.sikstack/` is always nested in its repo (or multi-repo host): `sikstack init` writes
    the marker. A missing marker, or one that cannot be read or parsed, comes back as `{}` with its problem, so it
    still counts as nested (never silently at-root) and every command but check refuses."""
    path = ROOT / NESTED_MARKER
    if not os.path.lexists(path):
        return {}, [f"missing (run `sikstack init` in {ROOT.parent} to write it)"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, [f"cannot be read as JSON ({exc})"]
    return (data if isinstance(data, dict) else {}), nested_marker_problems(data)


NESTED, NESTED_PROBLEMS = _load_nested()


def reload_nested() -> None:
    """Re-read `.agentic-nested.json` in place so module-level `NESTED` (imported by reference) reflects
    a merge that updated the marker on disk."""
    data, problems = _load_nested()
    if isinstance(NESTED, dict):
        NESTED.clear()
        NESTED.update(data)
    NESTED_PROBLEMS[:] = problems
HOST_ROOT = None
if NESTED is not None and isinstance(NESTED.get("host_root"), str) and NESTED["host_root"].strip() and not os.path.isabs(NESTED["host_root"]):
    HOST_ROOT = (ROOT / NESTED["host_root"]).resolve()
# The command prefix every printed hint uses: the plugin's bare `sikstack` command (its bin/ is on the Bash tool's
# PATH), or WORKFLOW_CMD from the environment when a caller names another.
WORKFLOW_CMD = os.environ.get("WORKFLOW_CMD", "").strip() or "sikstack"
# Appended to every printed `worktree start <P>` hint: a nested install's start needs the host branch
# (P35), which the operator names; at root it is empty, so the hints print exactly as before.
NESTED_HOST_BRANCH_ARG = " --host-branch <name>" if NESTED is not None else ""
# next's line in a linked checkout (0.24.0): the workflow state takes no commit there (sikstack's revisions are its
# history), and mark-committed records a slice's product commit in place of the workflow repo's; a slice finished with
# no product file uncommitted is recorded by its finish (wf_cloud_boundary.cloud_finish_commit_record).
WORKFLOW_COMMITS_NONE = ("workflow_commits=none -- sikstack's revisions are the workflow's history; product commits are "
                         "unchanged; after a slice's product commit run mark-committed <slice> (a slice finished with no "
                         "product file uncommitted is recorded at its finish)")
# Ends every printed `worktree start <P>` hint (0.36.0): a phase runs in its own worktree by default, started before
# its first slice; the operator's word keeps one on this checkout (0.24.0's tail said only their word started one).
WORKTREE_HINT_TAIL = " -- the default: run it before the phase's first slice start, unless the operator keeps the phase on this checkout"


def shown(path: Path) -> str:
    """A path as the operator's shell must type it: relative to the host root when nested (so
    `workflow/works/...` resolves from a session started at the host), else today's ROOT-relative
    string. OUTPUT ONLY -- a path persisted into index.json, slice.json, phase.json or events.jsonl
    stays ROOT-relative, because the state it points into lives in the nested repo."""
    if HOST_ROOT is not None:
        return os.path.relpath(path, HOST_ROOT)
    if NESTED is not None:  # a marker too broken to name its host: absolute, right from any cwd
        return str(path)
    return str(path.relative_to(ROOT))
