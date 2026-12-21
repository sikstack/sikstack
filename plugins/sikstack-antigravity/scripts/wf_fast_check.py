"""Each repo's fast check (P155): its record in the nested marker, `repo check` that shows and writes it, and the read
`pr base-in` runs after a real merge (wf_pr_record._base_in_checks)."""
from __future__ import annotations

from wf_store import HOST_ROOT, NESTED, NESTED_MARKER, nested_marker_problems, NESTED_REPO_NAME, ROOT, shown, WORKFLOW_CMD
from wf_model import nested_repos, now_iso, read_json
from wf_stamp import project_facts_mirror, write_json
from wf_ids import append_event
from wf_repos import _detect_repo_rules


# P155: each repo's fast check, the marker's top-level `fast_checks` ([{"repo": <name> | null, "command", "at"}], null
# on a single-repo install), never a `repos[]` entry's key: an older engine refuses an unknown key there, and only warns
# on an unknown top-level one. Recorded on the operator's word (`repo check --fast`); `pr base-in` runs it after a real
# merge (wf_pr_record). A malformed record is a validate error, never a marker problem: it only reads as none recorded.
FAST_CHECK_KEYS = ("repo", "command", "at")


def fast_checks_problems(raw, label: str = "fast_checks") -> list:
    if not isinstance(raw, list):
        return [f"{label} must be a list of objects with exactly {', '.join(FAST_CHECK_KEYS)}"]
    problems, seen = [], set()
    for i, entry in enumerate(raw):
        lab = f"{label}[{i}]"
        if not isinstance(entry, dict) or sorted(entry) != sorted(FAST_CHECK_KEYS):
            problems.append(f"{lab} must be an object with exactly {', '.join(FAST_CHECK_KEYS)}")
            continue
        repo = entry["repo"]
        if repo is not None and not (isinstance(repo, str) and NESTED_REPO_NAME.fullmatch(repo)):
            problems.append(f"{lab}.repo {repo!r} must be null (a single-repo install) or a registered repo's name")
        elif repo in seen:
            problems.append(f"{lab}.repo {repo!r} is listed twice")
        else:
            seen.add(repo)
        problems.extend(f"{lab}.{k} must be a non-empty string" for k in ("command", "at")
                        if not (isinstance(entry[k], str) and entry[k].strip()))
    return problems


def fast_check(repo):
    """The fast check recorded for `repo` (a registered name, or None on a single-repo install), else None."""
    raw = NESTED.get("fast_checks") if isinstance(NESTED, dict) else None
    if raw is None or fast_checks_problems(raw):
        return None
    return next((e["command"] for e in raw if e["repo"] == repo), None)


def fast_checks_validate(errors: list) -> None:
    if isinstance(NESTED, dict) and "fast_checks" in NESTED:
        errors.extend(f"{shown(ROOT / NESTED_MARKER)}: {p}" for p in fast_checks_problems(NESTED["fast_checks"]))


def repo_rules_files(repo) -> list:
    """A repo's rules files: the registry's for a registered one, else the host's tracked ones (`_detect_repo_rules`)."""
    if repo is not None:
        return list(next((r.get("rules") or [] for r in nested_repos() if r.get("name") == repo), []))
    return _detect_repo_rules(HOST_ROOT) if HOST_ROOT is not None else []


def cmd_repo_check(args) -> None:
    """Show (bare) or record (`--fast "<command>"`, on the operator's word) a repo's fast check: one record per repo,
    a new one replacing it. Writes only `.agentic-nested.json` (and the linked checkout's project facts)."""
    if NESTED is None:
        raise SystemExit(f"repo check: refused -- this is not a nested personal install (no {NESTED_MARKER} beside scripts/)")
    names = [r["name"] for r in nested_repos()]
    if args.repo is not None and not names:
        raise SystemExit("repo check: refused -- single-repo install: the host is the one repo; drop --repo")
    if args.repo is not None and args.repo not in names:
        raise SystemExit(f"repo check --repo {args.repo}: no registered repo has that name (registered: {', '.join(names)})")
    raw = NESTED.get("fast_checks")
    if raw is not None and fast_checks_problems(raw):
        raise SystemExit(f"repo check: {shown(ROOT / NESTED_MARKER)}'s fast_checks is malformed: "
                         f"{'; '.join(fast_checks_problems(raw))} -- fix it first; nothing was written")
    if args.fast is not None:
        if names and args.repo is None:
            raise SystemExit(f"repo check --fast: this multi-repo host needs --repo <name> (registered: {', '.join(names)}) -- nothing was written")
        if not args.fast.strip():
            raise SystemExit("repo check --fast needs the command, as the repo's rules files state it -- nothing was written")
        path = ROOT / NESTED_MARKER
        data = read_json(path)
        was = next((e["command"] for e in data.get("fast_checks") or [] if e["repo"] == args.repo), None)
        data["fast_checks"] = ([e for e in data.get("fast_checks") or [] if e["repo"] != args.repo]
                               + [{"repo": args.repo, "command": args.fast.strip(), "at": now_iso()}])
        problems = nested_marker_problems(data) + fast_checks_problems(data["fast_checks"])
        if problems:
            raise SystemExit(f"repo check: refused -- the result would be malformed: {'; '.join(problems)}")
        write_json(path, data)
        project_facts_mirror(data)
        NESTED["fast_checks"] = data["fast_checks"]
        append_event("fast_check_recorded", repo=args.repo, replaced=was is not None)
        print(f"repo check: recorded{f' (replacing: {was})' if was is not None else ''} -- written to {shown(path)}")
    for name in [args.repo] if args.repo is not None else names or [None]:
        command, flag = fast_check(name), f" --repo {name}" if name else ""
        print(f"fast_check={name or 'host'} " + (f"command={command}" if command else
              f"none -- pr base-in prints checks=due after a merge; on the operator's word record the one its rules files "
              f"state ({', '.join(repo_rules_files(name)) or 'none found'}): {WORKFLOW_CMD} repo check --fast \"<command>\"{flag}"))
