"""The pr-rules record (P51): each repo's PR ownership mode (solo or team), read, checked and written."""
from __future__ import annotations

from wf_store import NESTED, NESTED_MARKER, nested_marker_problems, NESTED_REPO_NAME, ROOT, shown
from wf_model import read_json
from wf_stamp import project_facts_mirror, write_json
from wf_gitio import _git, _json_at_ref

from wf_pr import PR_OWNERSHIP_KEYS, PR_OWNERSHIP_MODES, _pr_registry_names


# --- the PR rules record -------------------------------------------------------------------------

_UNSET = object()


def pr_rules_problems(raw, label: str = "pr_rules", repo_names=_UNSET) -> list:
    """Every way a PR rules record breaks its shape: `{"decided": [...]}` plus (P52) an optional `"ownership":
    [{"repo", "mode", "evidence", "at"}]`, `mode` solo or team, one per repo. `decided` is an older engine's list:
    nothing reads its entries, and it is still written (empty) because an older engine refuses a record without it."""
    if not isinstance(raw, dict) or "decided" not in raw or any(k not in ("decided", "ownership") for k in raw):
        return [f"{label} must be an object with decided (a list) and optionally ownership (a list of solo/team records)"]
    if not isinstance(raw["decided"], list):
        return [f"{label}.decided must be a list"]
    return _pr_ownership_problems(raw["ownership"], f"{label}.ownership", repo_names) if "ownership" in raw else []


def _pr_ownership_problems(ownership, label: str, names=_UNSET) -> list:
    """Every way the record's `ownership` list breaks its shape: entries of exactly PR_OWNERSHIP_KEYS, `mode`
    solo or team, `evidence` and `at` non-empty strings, `repo` null or a registered repo's name, one per repo."""
    if not isinstance(ownership, list):
        return [f"{label} must be a list of solo/team records"]
    problems, seen = [], set()
    if names is _UNSET:
        names = _pr_registry_names()
    for i, entry in enumerate(ownership):
        lab = f"{label}[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{lab} is not an object")
            continue
        gone = [k for k in PR_OWNERSHIP_KEYS if k not in entry]
        extra = sorted(str(k) for k in entry if k not in PR_OWNERSHIP_KEYS)
        if gone:
            problems.append(f"{lab}: missing field(s) {', '.join(gone)}")
        if extra:
            problems.append(f"{lab}: unknown field(s) {', '.join(extra)} (a record has exactly {', '.join(PR_OWNERSHIP_KEYS)})")
        if "mode" in entry and entry["mode"] not in PR_OWNERSHIP_MODES:
            problems.append(f"{lab}.mode {entry['mode']!r} is not one of {', '.join(PR_OWNERSHIP_MODES)}")
        for key in ("evidence", "at"):
            if key in entry and not (isinstance(entry[key], str) and entry[key].strip()):
                problems.append(f"{lab}.{key} must be a non-empty string")
        repo = entry.get("repo")
        if repo is not None and not (isinstance(repo, str) and NESTED_REPO_NAME.fullmatch(repo)):
            problems.append(f"{lab}.repo {repo!r} must be null or a registered repo's name")
        elif repo is not None and names is None:
            problems.append(f"{lab}.repo {repo!r}: this install has no repos registry, so repo is null (the host, or the root repo)")
        elif repo is not None and repo not in names:
            problems.append(f"{lab}.repo {repo!r} names no registered repo (registered: {', '.join(map(str, names))})")
        if repo in seen:
            problems.append(f"{lab}: {repo or 'the repo'} is recorded twice (one record per repo; a re-record replaces it)")
        seen.add(repo)
    return problems


def _marker_registry_names(marker):
    if not isinstance(marker, dict) or not isinstance(marker.get("repos"), list) or not marker["repos"]:
        return None
    return [r.get("name") for r in marker["repos"] if isinstance(r, dict)]


def _pr_rules_source(marker=None):
    """`(raw, where)`: the nested marker's `pr_rules` value (None when absent) and the marker's shown path. Every
    install has the marker (`init` writes it), so there is no other store."""
    where = shown(ROOT / NESTED_MARKER)
    src = NESTED if marker is None else marker
    return (src.get("pr_rules") if isinstance(src, dict) else None), where


def load_pr_ownership(marker=None) -> list:
    """The record's `ownership` list (`pr team --record`); `[]` when absent or the record is malformed."""
    raw, _where = _pr_rules_source(marker)
    names = _UNSET if marker is None else _marker_registry_names(marker)
    if raw is None or pr_rules_problems(raw, repo_names=names):
        return []
    return list(raw.get("ownership") or [])


def pr_team_mode(repo=None, marker=None):
    """"solo" or "team" as recorded for `repo` (None: a single-repo host's or a root install's one repo), else
    None (never recorded, or the record is malformed). A multi-repo host's null record answers for any repo it
    does not name. Read-only, no network: what `pr_open=`, the close and the stacking advice consult."""
    records = load_pr_ownership(marker)
    hit = next((r for r in records if r.get("repo") == repo), None)
    if hit is None and repo is not None:
        hit = next((r for r in records if r.get("repo") is None), None)
    return hit.get("mode") if hit else None


def _exact_ownership(repo, marker):
    """Exact recorded ownership mode for `repo` (no fallback to `repo is None`), else None."""
    hit = next((r for r in reversed(load_pr_ownership(marker)) if r.get("repo") == repo), None)
    return hit.get("mode") if hit else None


def pr_team_mode_merged(repo=None, branch_marker=None, base_marker=None, main_marker=None):
    """Effective `"solo"` or `"team"` for `repo` under a 3-way merge of `.agentic-nested.json` (`branch_marker`
    into `main_marker` / live `NESTED`, relative to `base_marker`), merging each ownership key (`repo` and the
    global `None` fallback) independently: if only one side changed a key, that side wins (including clearing it);
    if both changed it, the branch's non-null value wins, else main's."""
    main_mode = pr_team_mode(repo, main_marker)
    if not isinstance(branch_marker, dict) or branch_marker == base_marker:
        return main_mode
    cur_main = NESTED if main_marker is None else main_marker
    if cur_main == base_marker:
        return pr_team_mode(repo, branch_marker)

    def _merge_key(k):
        m_v = _exact_ownership(k, main_marker)
        b_v = _exact_ownership(k, branch_marker)
        base_v = _exact_ownership(k, base_marker) if isinstance(base_marker, dict) else None
        if b_v == base_v:
            return m_v
        if m_v == base_v:
            return b_v
        return b_v if b_v is not None else m_v

    return _merge_key(repo) or (_merge_key(None) if repo is not None else None)


def pr_team_mode_for_branch(branch):
    """Closure `repo -> mode` for pre-merge checks: reads `branch`'s `.agentic-nested.json` and its merge-base
    with `HEAD` once, resolving ownership per repo via `pr_team_mode_merged` against live `NESTED`."""
    if not isinstance(branch, str) or not branch:
        return pr_team_mode
    mb = _git(["merge-base", "HEAD", branch], check=False)
    base_marker = _json_at_ref(mb.stdout.strip(), NESTED_MARKER) if mb.returncode == 0 and mb.stdout.strip() else None
    branch_marker = _json_at_ref(branch, NESTED_MARKER)
    return lambda repo: pr_team_mode_merged(repo, branch_marker, base_marker)


def _pr_rules_write(record: dict, cmd: str):
    """Write the PR rules record where it lives (the nested marker's `pr_rules` key) after checking it;
    SystemExit (nothing written) when it would be malformed. Returns the path written."""
    if NESTED is None:
        raise SystemExit(f"{cmd}: refused -- the record lives in the nested marker, and this install has none -- nothing was written")
    path = ROOT / NESTED_MARKER
    marker = read_json(path)
    marker["pr_rules"] = record
    problems = nested_marker_problems(marker) + pr_rules_problems(record)
    if problems:
        raise SystemExit(f"{cmd}: refused -- the marker would be malformed: {'; '.join(problems)}")
    write_json(path, marker)
    project_facts_mirror(marker)
    return path


def pr_rules_validate(errors: list) -> None:
    """validate's rows for the PR rules record, where one exists. Errors, never marker problems: a
    malformed record must not stop every other command, it only empties `load_pr_ownership`."""
    raw, where = _pr_rules_source()
    if raw is None:
        return
    errors.extend(f"{where}: {p}" for p in pr_rules_problems(raw))
