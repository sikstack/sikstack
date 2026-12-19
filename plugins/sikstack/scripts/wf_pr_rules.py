"""The pr-rules record (P51): the operator's decided team-rule conflicts and the PR ownership mode, read, checked,
written and decided (`pr rules-decide`)."""
from __future__ import annotations

import re

from wf_store import NESTED, NESTED_MARKER, nested_marker_problems, NESTED_REPO_NAME, ROOT, shown, WORKFLOW_CMD
from wf_model import _one_line, nested_repos, now_iso, read_json
from wf_stamp import project_facts_mirror, write_json
from wf_ids import append_event

from wf_pr import (
    PR_OWNERSHIP_KEYS, PR_OWNERSHIP_MODES, _pr_registry_names, PR_RULE_CHOICES, PR_RULE_KEYS, PR_RULE_OPTIONAL_KEYS,
)


# --- the PR rules record (decided team-rule conflicts) ------------------------------------------

def pr_rules_problems(raw, label: str = "pr_rules") -> list:
    """Every way a PR rules record breaks its shape: `{"decided": [{"rule", "choice", "note", "at"[, "repo"]}]}`,
    `choice` team or ours, `rule` and `at` non-empty strings, `note` a string or null, `repo` null or a name;
    plus (P52) an optional `"ownership": [{"repo", "mode", "evidence", "at"}]`, `mode` solo or team, one per repo."""
    if not isinstance(raw, dict) or "decided" not in raw or any(k not in ("decided", "ownership") for k in raw):
        return [f"{label} must be an object with decided (a list of decisions) and optionally ownership (a list of solo/team records)"]
    decided = raw["decided"]
    if not isinstance(decided, list):
        return [f"{label}.decided must be a list of decisions"]
    problems = _pr_ownership_problems(raw["ownership"], f"{label}.ownership") if "ownership" in raw else []
    for i, entry in enumerate(decided):
        lab = f"{label}.decided[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{lab} is not an object")
            continue
        gone = [k for k in PR_RULE_KEYS if k not in entry]
        extra = sorted(str(k) for k in entry if k not in PR_RULE_KEYS + PR_RULE_OPTIONAL_KEYS)
        if gone:
            problems.append(f"{lab}: missing field(s) {', '.join(gone)}")
        if extra:
            problems.append(f"{lab}: unknown field(s) {', '.join(extra)} (a decision has {', '.join(PR_RULE_KEYS)}, and optionally repo)")
        for key in ("rule", "at"):
            if key in entry and not (isinstance(entry[key], str) and entry[key].strip()):
                problems.append(f"{lab}.{key} must be a non-empty string")
        if "choice" in entry and entry["choice"] not in PR_RULE_CHOICES:
            problems.append(f"{lab}.choice {entry['choice']!r} is not one of {', '.join(PR_RULE_CHOICES)}")
        if entry.get("note") is not None and not isinstance(entry.get("note"), str):
            problems.append(f"{lab}.note must be a string or null")
        repo = entry.get("repo")
        if repo is not None and not (isinstance(repo, str) and NESTED_REPO_NAME.fullmatch(repo)):
            problems.append(f"{lab}.repo {repo!r} must be null or a registered repo's name")
    return problems


def _pr_ownership_problems(ownership, label: str) -> list:
    """Every way the record's `ownership` list breaks its shape: entries of exactly PR_OWNERSHIP_KEYS, `mode`
    solo or team, `evidence` and `at` non-empty strings, `repo` null or a registered repo's name, one per repo."""
    if not isinstance(ownership, list):
        return [f"{label} must be a list of solo/team records"]
    problems, seen = [], set()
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


def _pr_rules_source():
    """`(raw, where)`: the nested marker's `pr_rules` value (None when absent) and the marker's shown path. Every
    install has the marker (`init` writes it), so there is no other store."""
    where = shown(ROOT / NESTED_MARKER)
    return (NESTED.get("pr_rules") if isinstance(NESTED, dict) else None), where


def load_pr_rules() -> list:
    """The operator's decided team-rule conflicts: the nested marker's `pr_rules.decided`.
    `[]` when absent or malformed (validate reports a malformed record). The team's
    rules themselves are never recorded: the `pr` skill reads them live from the repo each time."""
    raw, _where = _pr_rules_source()
    if raw is None or pr_rules_problems(raw):
        return []
    return list(raw["decided"])


_PR_NO_REVIEW_EXPLICIT = re.compile(
    r"\bno-review-(?:heading|section)s?\b"
    r"|\b(?:no|without|omit(?:s|ting)?|drop(?:s|ping)?)\s+(?:a\s+|the\s+)?[`\"']?##\s*review\b"
    r"|\b(?:no|without|omit(?:s|ting)?|drop(?:s|ping)?)\s+(?:a\s+|the\s+)?[`\"']?review[`\"']?\s+(?:section|heading)s?\b",
    re.I,
)


def _pr_rule_is_no_review(rule) -> bool:
    """True when a decided rule explicitly names omitting the PR body's `## Review` heading/section
    (`no-review-heading`, `no-review-section`, or `no`/`without`/`omit`/`drop` with `## Review`
    or `Review section`/`heading`). Polarity is strictly `--choice team` (omit) vs `--choice ours`
    (keep), never negated `--rule` prose."""
    return isinstance(rule, str) and bool(_PR_NO_REVIEW_EXPLICIT.search(rule))


def pr_rule_omits_review(repo=None):
    """The matching rule text when decided `pr_rules` omit `## Review` for `repo` (`choice == 'team'`),
    else None. Repo-specific decisions beat global (`repo: None`) ones; within a scope the latest matching
    entry wins, so a later `--choice ours` re-enables `## Review`."""
    decided = load_pr_rules()
    scopes = (repo, None) if repo is not None else (None,)
    for scope in scopes:
        matches = [d for d in decided if d.get("repo") == scope and _pr_rule_is_no_review(d.get("rule"))]
        if matches:
            last = matches[-1]
            return last["rule"] if last.get("choice") == "team" else None
    return None


def load_pr_ownership() -> list:
    """The record's `ownership` list (`pr team --record`); `[]` when absent or the record is malformed."""
    raw, _where = _pr_rules_source()
    if raw is None or pr_rules_problems(raw):
        return []
    return list(raw.get("ownership") or [])


def pr_team_mode(repo=None):
    """"solo" or "team" as recorded for `repo` (None: a single-repo host's or a root install's one repo), else
    None (never recorded, or the record is malformed). A multi-repo host's null record answers for any repo it
    does not name. Read-only, no network: what `pr_open=`, the close and the stacking advice consult."""
    records = load_pr_ownership()
    hit = next((r for r in records if r.get("repo") == repo), None)
    if hit is None and repo is not None:
        hit = next((r for r in records if r.get("repo") is None), None)
    return hit.get("mode") if hit else None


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
    malformed record must not stop every other command, it only empties `load_pr_rules`."""
    raw, where = _pr_rules_source()
    if raw is None:
        return
    errors.extend(f"{where}: {p}" for p in pr_rules_problems(raw))


def cmd_pr_rules_decide(args: argparse.Namespace) -> None:
    """Show (bare) or record (--rule --choice) one team-rule conflict the operator decided -- the record
    update-workspace and the installer keep; the team's rules themselves are read live, never stored."""
    repos = nested_repos()
    if args.repo is not None:
        if not repos:
            raise SystemExit("pr rules --repo: refused -- a multi-repo host only; drop --repo")
        if args.repo not in [r["name"] for r in repos]:
            raise SystemExit(f"pr rules --repo {args.repo}: no registered repo has that name")
    if args.rule is None:
        if args.choice is not None or args.note is not None or args.repo is not None:
            raise SystemExit("pr rules: --choice, --note and --repo belong to --rule \"<what>\"")
        decided = load_pr_rules()
        print(f"pr_rules={len(decided)} decided")
        for d in decided:
            print(f"  {d.get('repo') or 'every repo'}: {_one_line(d.get('rule'))} -> {d.get('choice')}"
                  + (f" ({_one_line(d.get('note'))})" if d.get("note") else "") + f" [{d.get('at')}]")
        return
    if not args.rule.strip() or args.choice is None:
        raise SystemExit("pr rules needs --rule \"<what the team rule says>\" and --choice team|ours")
    raw, where = _pr_rules_source()
    if raw is not None and pr_rules_problems(raw):
        raise SystemExit(f"pr rules: {where} is malformed; fix it first (run: {WORKFLOW_CMD} check --no-rebuild) -- nothing was written")
    record = dict(raw) if raw is not None else {"decided": []}  # keeps `ownership` (P52) as it stands
    record["decided"] = list(record["decided"])
    entry = {"rule": args.rule.strip(), "choice": args.choice, "note": (args.note or "").strip() or None, "at": now_iso()}
    if args.repo is not None:
        entry["repo"] = args.repo
    replaced = [d for d in record["decided"] if d.get("rule") == entry["rule"] and d.get("repo") == entry.get("repo")]
    record["decided"] = [d for d in record["decided"] if d not in replaced] + [entry]
    path = _pr_rules_write(record, "pr rules")
    append_event("pr_rule_decided", rule=entry["rule"], choice=entry["choice"], repo=entry.get("repo"))
    print(f"pr rules: {'replaced' if replaced else 'recorded'} -- {entry.get('repo') or 'every repo'}: {entry['rule']} -> {entry['choice']} ({shown(path)})")
    print(f"pr_rules={len(record['decided'])} decided")
