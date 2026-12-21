"""Commit conventions (`repo convention`), the multi-repo registry and its `repo` verbs (`cmd_nested_repos`: list, add,
remove, rules, detect-rules, map-anchors)."""
from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
from pathlib import Path

from wf_store import (
    _repo_path_problem, HOST_ANCHOR_KEYS, HOST_ROOT, NESTED, NESTED_MARKER, nested_marker_problems, NESTED_REPO_NAME,
    ROOT, shown, WORKFLOW_CMD,
)
from wf_model import _git_work_tree_root, _one_line, ARCHIVED, MAIN_HOST, nested_repo_path, nested_repos, read_json
from wf_stamp import project_facts_mirror, write_json
from wf_host_block import PROBLEMS as host_block_problems, refresh_host_block
from wf_ids import append_event, phase_dirs
from wf_gitio import _rev_parse
from wf_phases import _with_repo_anchors
from wf_cold import archived_phase_files as cold_archived_phase_files, hydrate as cold_hydrate

from wf_repo_base import _phase_repo_path


# The single-repo `next` line's two openings (0.20.0). The skills that hold the first product commit (commit,
# create-phase, sik-mode) name COMMIT_STYLE_NOT_AGREED as written; tests/static_pins.py pins that they do.
COMMIT_STYLE_NOT_AGREED = "commit_style=not agreed yet"
COMMIT_STYLE_AGREED = "commit_style=agreed"


def single_repo_commit_style_line(conv: dict) -> str:
    """`next`'s one line in a single-repo install: whether the operator has agreed how this repo's commits, branches
    and pull requests look. Not agreed, it says what to offer (the style the marker recorded from the repo, else the
    one its recent commits show, or the commit skill's) and the command that records the answer; the first product
    commit waits for it."""
    if conv.get("confirmed") is True:
        return (f"{COMMIT_STYLE_AGREED} (Co-Authored-By trailers {conv.get('coauthor_trailers')}) -- follow it for commits, "
                f"branches and pull requests; read it with: {WORKFLOW_CMD} repo convention")
    seen = f"the style recorded from this repo ({_one_line(conv.get('inferred'))})" if conv.get("inferred") else "the style its recent commits show"
    return (f"{COMMIT_STYLE_NOT_AGREED} -- before the first commit to this repo, agree with the operator how its commits, "
            f"branches and pull requests look: offer {seen}, or the commit skill's (type(scope): summary); "
            f"then: {WORKFLOW_CMD} repo convention --confirm --text \"<the style>\" --trailers allowed|forbidden")


def effective_repo_convention(repo: dict, host_conv=None) -> dict:
    """P40 (Decision 12): repo X's effective convention on a multi-repo host, where the top-level
    `commit_convention` is "the rules for every repo" and X's own (null = inherit) is more specific.

    - text: the host-level text, then X's own, each labelled (both shown);
    - confirmed: X's own `confirmed`, or the host-level one when X's convention is null;
    - trailers: `forbidden` if either forbids, else X's own when it records allowed/forbidden, else the host's.

    `state` is what `repo list`, `repo convention` and `next`'s `repo_conventions=` all print:
    `UNCONFIRMED` whenever the effective `confirmed` is false (an inherited convention under an
    unconfirmed host included), else `inherited` for a null convention, else `confirmed`.
    `host_conv` defaults to the loaded marker's; `repo convention --confirm` passes the one it just wrote."""
    if host_conv is None:
        host_conv = NESTED.get("commit_convention") if NESTED is not None else None
    host = host_conv if isinstance(host_conv, dict) else {}
    own = repo.get("commit_convention")
    host_trailers = host.get("coauthor_trailers") or "unknown"
    parts = [f"every repo: {host['text']}"] if host.get("text") else []
    if own is None:
        confirmed = host.get("confirmed") is True
        trailers = host_trailers
    else:
        confirmed = own.get("confirmed") is True
        own_trailers = own.get("coauthor_trailers")
        if "forbidden" in (host_trailers, own_trailers):
            trailers = "forbidden"
        else:
            trailers = own_trailers if own_trailers in ("allowed", "forbidden") else host_trailers
        if own.get("text"):
            parts.append(f"{repo['name']}: {own['text']}")
    state = "UNCONFIRMED" if not confirmed else ("inherited" if own is None else "confirmed")
    return {"state": state, "confirmed": confirmed, "coauthor_trailers": trailers, "text": "\n".join(parts) or None,
            "inferred": None if own is None else own.get("inferred"), "inherits": own is None}


def _repo_convention_lines(repo: dict, host_conv=None) -> list:
    """One registry entry's block in `repo convention` (bare multi-repo, and `--repo`): its effective values."""
    eff = effective_repo_convention(repo, host_conv)
    lines = [f"repo={repo['name']} path={repo['path']}/ commit_convention={eff['state']} coauthor_trailers={eff['coauthor_trailers']}",
             "inferred:",
             "(inherits the host-level convention, the rules for every repo)" if eff["inherits"] else (eff["inferred"] or "(nothing inferred)"),
             "text:",
             eff["text"] or "(none -- not confirmed yet)"]
    if eff["state"] == "UNCONFIRMED" and eff["inherits"]:
        lines.append(f"{repo['name']} inherits the unconfirmed host-level conventions: confirm those (the rules for every repo) with the operator before its first product commit, "
                     f"then: {WORKFLOW_CMD} repo convention --confirm --text \"<conventions>\" --trailers allowed|forbidden "
                     f"(or record {repo['name']}'s own: --confirm --repo {repo['name']} ...)")
    elif eff["state"] == "UNCONFIRMED":
        lines.append(f"confirm {repo['name']}'s conventions (commits, branches and pull requests) with the operator before its first product commit, "
                     f"then: {WORKFLOW_CMD} repo convention --confirm --repo {repo['name']} --text \"<conventions>\" --trailers allowed|forbidden")
    return lines


def _repo_conventions_line(repos: list) -> str:
    """`next`'s one multi-repo summary line (S1 §5): the count by effective state with the UNCONFIRMED
    names and the command that confirms them, or that nothing needs confirming."""
    states = [(repo["name"], effective_repo_convention(repo)["state"]) for repo in repos]
    unconfirmed = [name for name, state in states if state == "UNCONFIRMED"]
    if not unconfirmed:
        return f"repo_conventions={len(repos)} (all confirmed or inherited) -- per repo: {WORKFLOW_CMD} repo convention --repo <name>"
    confirmed = sum(1 for _, state in states if state == "confirmed")
    inherited = sum(1 for _, state in states if state == "inherited")
    return (f"repo_conventions={len(repos)} (confirmed {confirmed}, inherited {inherited}, UNCONFIRMED {len(unconfirmed)}: {', '.join(unconfirmed)}) "
            f"-- confirm each UNCONFIRMED repo's conventions before its first product commit: "
            f"{WORKFLOW_CMD} repo convention --confirm --repo <name> --text \"<conventions>\" --trailers allowed|forbidden")


def _nested_convention_repo(args: argparse.Namespace, path: Path) -> None:
    """`repo convention --repo <name>` on a multi-repo host (P40): show that repo's effective block,
    `--confirm` its own convention, or `--inherit` (set it back to null). Validate-then-write, one event."""
    repos = nested_repos()
    names = [repo["name"] for repo in repos]
    if args.repo not in names:
        raise SystemExit(f"repo convention: refused -- no registered repo named {args.repo!r} (registered: {', '.join(names)}; "
                         f"list them with: {WORKFLOW_CMD} repo list)")
    if not (args.confirm or args.inherit):
        print("\n".join(_repo_convention_lines(repos[names.index(args.repo)])))
        return
    data = read_json(path)
    entries = data.get("repos") if isinstance(data.get("repos"), list) else []
    entry = next((e for e in entries if isinstance(e, dict) and e.get("name") == args.repo), None)
    if entry is None:  # the marker changed under us; never write a guess
        raise SystemExit(f"repo convention: refused -- {shown(path)} no longer registers {args.repo!r}")
    previous = entry.get("commit_convention")
    if args.inherit:
        if previous is None:
            print(f"repo convention: {args.repo} already inherits the host-level convention -- nothing written")
            print("\n".join(_repo_convention_lines(entry, data.get("commit_convention"))))
            return
        entry["commit_convention"] = None
    else:
        base = dict(previous) if isinstance(previous, dict) else {"inferred": None, "confirmed": False, "text": None, "coauthor_trailers": "unknown"}
        entry["commit_convention"] = dict(base, text=args.text, confirmed=True, coauthor_trailers=args.trailers)
    problems = nested_marker_problems(data)
    if problems:  # never write a marker validate would reject
        raise SystemExit(f"repo convention: refused -- the result would be malformed: {'; '.join(problems)}")
    write_json(path, data)
    project_facts_mirror(data)
    was_confirmed = isinstance(previous, dict) and previous.get("confirmed") is True
    if args.inherit:
        append_event("nested_convention_inherited", repo=args.repo, previously_confirmed=was_confirmed)
        print(f"repo convention: {args.repo} now inherits the host-level convention (its own was {'confirmed' if was_confirmed else 'UNCONFIRMED'}) -- written to {shown(path)}")
    else:
        append_event("nested_convention_confirmed", repo=args.repo, coauthor_trailers=args.trailers, previously_confirmed=was_confirmed)
        print(f"repo convention: {args.repo} confirmed{' (replacing the earlier confirmation)' if was_confirmed else ''} -- written to {shown(path)}")
    print("\n".join(_repo_convention_lines(entry, data.get("commit_convention"))))


def cmd_nested_convention(args: argparse.Namespace) -> None:
    """Show (bare) or record (--confirm) a nested install's host conventions for commits, branches and pull requests.

    The installer cannot ask (it runs non-interactively), so it records what it inferred from the
    host's git log and CONTRIBUTING with `confirmed: false`; the orchestrator asks the operator
    before the first product commit and records the answer here -- the convention text and whether
    Claude `Co-Authored-By` trailers are allowed in the host repo. Writes only `.agentic-nested.json`.

    On a multi-repo host (P40) the host-level convention is the rules for every repo, and each
    registered repo may carry its own (`--repo <name>`; `--inherit` sets it back to null); a repo's
    effective convention composes the two (`effective_repo_convention`)."""
    if NESTED is None:
        raise SystemExit(f"repo convention: refused -- this is not a nested personal install (no {NESTED_MARKER} beside scripts/); "
                         "commits here follow the workspace's own Commit Convention")
    if args.inherit and args.confirm:
        raise SystemExit(f"repo convention: --inherit and --confirm exclude each other: --inherit sets a repo's own convention back to null "
                         f"({WORKFLOW_CMD} repo convention --repo <name> --inherit)")
    if args.inherit and args.repo is None:
        raise SystemExit(f"repo convention: --inherit needs --repo <name> (the host-level convention has nothing to inherit from): "
                         f"{WORKFLOW_CMD} repo convention --repo <name> --inherit")
    if (args.text is not None or args.trailers is not None) and not args.confirm:
        raise SystemExit(f"--text and --trailers belong to --confirm: {WORKFLOW_CMD} repo convention --confirm --text \"...\" --trailers allowed|forbidden")
    if args.repo is not None and not nested_repos():
        raise SystemExit("repo convention: refused -- single-repo install: the host is the one repo; drop --repo")
    path = ROOT / NESTED_MARKER
    if args.confirm:
        whose = f"{args.repo}'s" if args.repo is not None else "the host's"
        if not (args.text or "").strip():
            raise SystemExit(f"repo convention --confirm needs --text \"<{whose} conventions for commits, branches and pull requests, as the operator confirmed them>\"")
        if args.trailers is None:
            raise SystemExit(f"repo convention --confirm needs --trailers allowed|forbidden (may Claude Co-Authored-By trailers appear in {args.repo + ' commits' if args.repo is not None else 'host commits'}?)")
    if args.repo is not None:
        _nested_convention_repo(args, path)
        return
    if args.confirm:
        data = read_json(path)
        previous = dict(data["commit_convention"])
        data["commit_convention"] = dict(previous, text=args.text, confirmed=True, coauthor_trailers=args.trailers)
        problems = nested_marker_problems(data)
        if problems:  # cannot happen from a valid marker, but never write a marker validate would reject
            raise SystemExit(f"repo convention: refused -- the result would be malformed: {'; '.join(problems)}")
        write_json(path, data)
        project_facts_mirror(data)
        append_event("nested_convention_confirmed", coauthor_trailers=args.trailers, previously_confirmed=previous.get("confirmed") is True)
        print(f"repo convention: confirmed{' (replacing the earlier confirmation)' if previous.get('confirmed') is True else ''} -- written to {shown(path)}")
        conv = data["commit_convention"]
    else:
        conv = NESTED["commit_convention"]
    repos = nested_repos()
    print(f"nested_host={HOST_ROOT}")
    if repos:  # P40 multi-repo: the host-level block is the rules for every repo
        print("scope=every repo")
    print(f"commit_convention={'confirmed' if conv.get('confirmed') is True else 'UNCONFIRMED'}")
    print(f"coauthor_trailers={conv.get('coauthor_trailers')}")
    print("inferred:")
    print(conv.get("inferred") or "(nothing inferred)")
    print("text:")
    print(conv.get("text") or "(none -- not confirmed yet)")
    if conv.get("confirmed") is not True:
        print(f"confirm the host's conventions (commits, branches and pull requests) with the operator before the first product commit, then: {WORKFLOW_CMD} repo convention --confirm --text \"<conventions>\" --trailers allowed|forbidden")
    for repo in repos:
        print()
        print("\n".join(_repo_convention_lines(repo, conv)))


# P40: the multi-repo registry's helpers, its `validate` rows and the `repo list` command. Every
# path below resolves against the MAIN host checkout (`nested_repo_path`), and every per-repo git
# call is preceded by `_git_work_tree_root`, because `git -C` on a plain directory answers for the host.
NESTED_REPO_RULE_NAMES = ("AGENTS.md", "CLAUDE.md")


def _repo_git(path: Path, *cmd: str):
    """`git <cmd>` run in `path`; None when git cannot run at all (validate never fails on that)."""
    try:
        return subprocess.run(["git", *cmd], cwd=str(path), capture_output=True, text=True, timeout=60)
    except Exception:  # noqa: BLE001 - no git binary or a vanished dir: the caller skips the check
        return None


def _detect_repo_rules(path: Path) -> list:
    """A repo's own rules files, repo-relative and sorted: every tracked `AGENTS.md` / `CLAUDE.md` at
    any depth, plus `.agents/skills/*/SKILL.md`. Tracked files only (`ls-files`), so build output and
    ignored copies never count."""
    proc = _repo_git(path, "ls-files", "-z")
    if proc is None or proc.returncode != 0:
        return []
    found = []
    for f in proc.stdout.split("\0"):
        parts = f.split("/") if f else []
        if parts and (parts[-1] in NESTED_REPO_RULE_NAMES
                      or (len(parts) == 4 and parts[:2] == [".agents", "skills"] and parts[3] == "SKILL.md")):
            found.append(f)
    return sorted(found)


def _repo_origin_head(path: Path):
    """The branch a repo's `origin/HEAD` points at (`main`, `dev`, ...), or None."""
    proc = _repo_git(path, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    target = proc.stdout.strip() if proc is not None and proc.returncode == 0 else ""
    return target.split("/", 1)[1] if target.startswith("origin/") and len(target) > len("origin/") else None


def _host_tracked_count(host: Path):
    """How many files the host's git tracks; None when it cannot say (no git, not a work tree)."""
    proc = _repo_git(host, "ls-files", "-z")
    if proc is None or proc.returncode != 0:
        return None
    return len([f for f in proc.stdout.split("\0") if f])


def _nested_dir_name() -> str:
    """The nested workspace's dir, host-relative (normally `workflow`)."""
    return Path(os.path.relpath(ROOT, HOST_ROOT)).as_posix()


def _workspace_paths() -> list:
    """The host-side workspace files that must never be tracked inside a product repo: the nested
    dir, `CLAUDE.local.md`, `.claude/settings.local.json`, and the installed skill dirs and agent
    files the marker's `installed` names."""
    paths = [_nested_dir_name(), "CLAUDE.local.md", ".claude/settings.local.json"]
    inst = NESTED.get("installed") if isinstance(NESTED.get("installed"), dict) else {}
    paths += [f".claude/skills/{n}" for n in inst.get("skills") or []]
    paths += [f".claude/agents/{n}.md" for n in inst.get("agents") or []]
    return paths


def _unregistered_child_repos(host: Path, repos: list) -> list:
    """Depth-1 dirs of the host holding a `.git` (dir or file) that the registry does not list; the
    nested workspace's own dir is never one."""
    registered = {r["path"] for r in repos}
    skip = {_nested_dir_name().split("/", 1)[0]}
    try:
        children = sorted(e.name for e in host.iterdir() if e.is_dir() and not e.is_symlink() and os.path.lexists(e / ".git"))
    except OSError:
        return []
    return [c for c in children if c not in registered and c not in skip]


def nested_repo_checks(errors: list, warnings: list) -> None:
    """`validate`'s multi-repo rows (P40; D40's two ignore guarantees are the visible-repo and
    tracked-workspace-file errors). Called only when `nested_repos()` is non-empty, so a single-repo
    install never reaches it. Errors: a registered repo missing or not a git work tree root, visible
    to the host's git, or tracking a workspace file. Warnings (anything a live parallel set downstream
    could trip, since the installer's `--update` runs validate with check=True): an
    unregistered depth-1 child repo, a missing rules file, a host that tracks files."""
    host = MAIN_HOST or HOST_ROOT
    repos = nested_repos()
    workspace = _workspace_paths()
    for repo in repos:
        name, rel = repo["name"], repo["path"]
        path = nested_repo_path(repo)
        if not path.exists():
            errors.append(f"nested install: repo {name} ({rel}/) is missing from the host {host} -- restore it or run: {WORKFLOW_CMD} repo remove {name}")
            continue
        if not _git_work_tree_root(path):
            errors.append(f"nested install: repo {name} ({rel}/) is not a git work tree root -- restore it or run: {WORKFLOW_CMD} repo remove {name}")
            continue
        ignored = _repo_git(host, "check-ignore", "-q", f"{rel}/")
        if ignored is not None and ignored.returncode == 1:
            errors.append(f"nested install: repo {name} ({rel}/) is visible to the host's git -- run `sikstack init` on the host to write its exclude line")
        tracked = _repo_git(path, "ls-files", "-z", "--", *workspace)
        if tracked is not None and tracked.returncode == 0:
            files = [f for f in tracked.stdout.split("\0") if f]
            hits = [w for w in workspace if any(f == w or f.startswith(w + "/") for f in files)]
            if hits:
                errors.append(f"nested install: repo {name} tracks workspace file(s) {', '.join(hits)} -- untrack them (git -C {rel} rm -r --cached -- {' '.join(hits)})")
        for rule in repo.get("rules") or []:
            if not os.path.lexists(path / rule):
                warnings.append(f"nested install: repo {name} rules file {rule} is missing")
    for child in _unregistered_child_repos(host, repos):
        warnings.append(f"nested install: {child}/ is a git repo the registry does not list ({WORKFLOW_CMD} repo add {child}, or ignore it)")
    count = _host_tracked_count(host)
    if count:
        warnings.append(f"nested install: the multi-repo host tracks {count} file(s); product belongs in the repos")
    unloaded = _unloaded_guides_warning(repos)
    if unloaded:
        warnings.append(unloaded)


# Claude Code's instruction files (https://code.claude.com/docs/en/memory, "When Claude Code reads AGENTS.md" and
# "Choose which instruction files load"): by default it reads AGENTS.md only when no CLAUDE.md, .claude/CLAUDE.md or
# CLAUDE.local.md sits in the working directory or above it (the user's own ~/.claude/CLAUDE.md does not count), and
# nothing under a .agents/ folder is ever read. The Project instructions setting (/config) set to
# claude-md-and-agents-md reads both; in ~/.claude/settings.json it is pluginConfigs.<id>.options.instructionFiles,
# with <id> cc-plugin-agents-md@builtin (agents-md@builtin before Claude Code v2.1.285).
INSTRUCTION_FILES_COUNTING = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")
INSTRUCTION_FILES_PLUGINS = ("cc-plugin-agents-md@builtin", "agents-md@builtin")
INSTRUCTION_FILES_BOTH = "claude-md-and-agents-md"
AGENTS_MD_IMPORT = re.compile(r"(?:^|\s)@(?:\./)?AGENTS\.md(?=\s|$)", re.M)


def _claude_config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def _counting_instruction_file(start: Path):
    """The first CLAUDE.md, .claude/CLAUDE.md or CLAUDE.local.md at `start` or above it, or None; the user's own
    `<config dir>/CLAUDE.md` never counts."""
    skip = {(_claude_config_dir() / "CLAUDE.md").resolve(), (Path.home() / ".claude" / "CLAUDE.md").resolve()}
    for folder in (start, *start.parents):
        for name in INSTRUCTION_FILES_COUNTING:
            path = folder / name
            if path.is_file() and path.resolve() not in skip:
                return path
    return None


def _instruction_files_setting():
    """`instructionFiles` from `<config dir>/settings.json`'s pluginConfigs, or None when unset or unreadable."""
    try:
        data = json.loads((_claude_config_dir() / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    configs = data.get("pluginConfigs") if isinstance(data, dict) else None
    for plugin in INSTRUCTION_FILES_PLUGINS:
        entry = configs.get(plugin) if isinstance(configs, dict) else None
        options = entry.get("options") if isinstance(entry, dict) else None
        value = options.get("instructionFiles") if isinstance(options, dict) else None
        if isinstance(value, str):
            return value
    return None


def _agents_md_imported(folder: Path) -> bool:
    """Whether the CLAUDE.md beside an AGENTS.md brings it in: an `@AGENTS.md` import, or a symlink to it."""
    claude = folder / "CLAUDE.md"
    try:
        if claude.is_symlink() and claude.resolve() == (folder / "AGENTS.md").resolve():
            return True
        return claude.is_file() and AGENTS_MD_IMPORT.search(claude.read_text(encoding="utf-8")) is not None
    except (OSError, UnicodeDecodeError):
        return False


def _unloaded_guides_warning(repos: list):
    """One `check` warning per multi-repo host (P157 item 8), or None: a CLAUDE.md, .claude/CLAUDE.md or CLAUDE.local.md
    at the host or above it (a nested install's own CLAUDE.local.md is one), the Project instructions setting not
    `claude-md-and-agents-md`, and registered repos tracking an AGENTS.md that no CLAUDE.md beside it imports, or files
    under .agents/. It names those files, their count and the setting. Advice only."""
    if HOST_ROOT is None:
        return None
    counting = _counting_instruction_file(HOST_ROOT)
    if counting is None or _instruction_files_setting() == INSTRUCTION_FILES_BOTH:
        return None
    guides, dotted = [], []
    for repo in repos:
        path = nested_repo_path(repo)
        if not path.is_dir() or not _git_work_tree_root(path):
            continue
        for rel in _detect_repo_rules(path):
            parts = rel.split("/")
            if parts[0] == ".agents":
                dotted.append(f"{repo['path']}/{rel}")
            elif parts[-1] == "AGENTS.md" and not _agents_md_imported(path / posixpath.dirname(rel)):
                guides.append(f"{repo['path']}/{rel}")
    if not guides and not dotted:
        return None
    parts = []
    if guides:
        parts.append(f"{len(guides)} AGENTS.md file(s) that no CLAUDE.md beside them imports ({', '.join(guides)}) never load, "
                     f"because {counting} counts as a CLAUDE.md for every session started at the host, and Claude Code then "
                     "reads CLAUDE.md files only")
    if dotted:
        parts.append(f"{len(dotted)} file(s) under .agents/ ({', '.join(dotted)}) are never read by Claude Code, under any setting "
                     "(import what an agent needs from a CLAUDE.md)")
    fix = (f" -- to load AGENTS.md beside CLAUDE.md, set /config Project instructions to {INSTRUCTION_FILES_BOTH}, or in "
           f"{_claude_config_dir() / 'settings.json'}: \"pluginConfigs\": {{\"{INSTRUCTION_FILES_PLUGINS[0]}\": "
           f"{{\"options\": {{\"instructionFiles\": \"{INSTRUCTION_FILES_BOTH}\"}}}}}} ({INSTRUCTION_FILES_PLUGINS[1]} before "
           "Claude Code v2.1.285)") if guides else ""
    return "nested install: registered repos' guides will not reach an agent: " + "; ".join(parts) + fix


def _repo_branch_now(path: Path) -> str:
    if not path.exists():
        return "(missing)"
    if not _git_work_tree_root(path):
        return "(not a git work tree root)"
    proc = _repo_git(path, "symbolic-ref", "-q", "--short", "HEAD")
    return proc.stdout.strip() if proc is not None and proc.returncode == 0 and proc.stdout.strip() else "(detached)"


def _print_nested_repos(repos: list) -> None:
    host = MAIN_HOST or HOST_ROOT
    if not repos:
        print(f"repos=none -- a single-repo nested install: the host {HOST_ROOT} is the one product repo "
              f"(a host that tracks no files registers its repos with: {WORKFLOW_CMD} repo add <path>)")
        return
    print(f"nested_host={HOST_ROOT}")
    if host != HOST_ROOT:
        print(f"main_host={host} (registry paths resolve here, never in this worktree set)")
    print(f"repos={len(repos)}")
    for repo in repos:
        path = nested_repo_path(repo)
        print(f"repo={repo['name']} path={repo['path']}/ branch={_repo_branch_now(path)} "
              f"default_branch={repo.get('default_branch') or 'none'} convention={effective_repo_convention(repo)['state']} rules={len(repo.get('rules') or [])}")


def _repo_anchor_holders(name: str) -> list:
    """Active phases whose phase.json holds `repo_anchors.<name>` (their phase scope reads that repo).
    Read defensively: the key is written from P40.S5 on, and absent means no hold."""
    holders = []
    for d in phase_dirs():
        try:
            anchors = read_json(d / "phase.json").get("repo_anchors")
        except (OSError, ValueError):
            continue
        if isinstance(anchors, dict) and name in anchors:
            holders.append(d.name)
    return holders


def cmd_nested_repos(args: argparse.Namespace) -> None:
    """Show (bare) or edit a multi-repo host's registry of product repos: `--add`, `--remove`,
    `--rules --set`, `--detect-rules` (P40).

    The registry is the marker's optional `repos` list; a non-empty one makes the install multi-repo.
    `--add` on a single-repo install is allowed only when the host tracks no files: a host that is
    itself a product repo is not a multi-repo host. `--remove` is refused while an active phase holds
    the repo's anchors. Writes `.agentic-nested.json` (validated first, as `repo convention`
    does) plus one event per change, then the repo lines of the host's CLAUDE.local.md block follow the
    registry (`wf_host_block`: only those lines, only on a difference); the exclude line is `sikstack init`'s."""
    if NESTED is None:
        raise SystemExit(f"repo: refused -- this is not a nested personal install (no {NESTED_MARKER} beside scripts/); "
                         "an at-root workspace's repo is its one product repo")
    path = ROOT / NESTED_MARKER
    host = MAIN_HOST or HOST_ROOT
    current = nested_repos()
    if args.map_anchors is not None:
        _map_repo_anchors(args.map_anchors, current)
        return
    if args.add is None and args.remove is None and args.rules is None and args.detect_rules is None:
        _print_nested_repos(current)
        return
    data = read_json(path)
    repos = [dict(r) for r in data.get("repos") or []]
    if args.add is not None:
        raw = args.add
        rel = os.path.relpath(Path(raw).resolve(), host) if os.path.isabs(raw) else posixpath.normpath(raw.replace(os.sep, "/"))
        rel = Path(rel).as_posix()
        refused = "repo add: refused -- nothing was written"
        if not repos:
            count = _host_tracked_count(host)
            if count is None or count > 0:
                tracked = "is not a git work tree" if count is None else f"tracks {count} file(s)"
                raise SystemExit(f"{refused}: the host {host} {tracked}, so it is not a multi-repo host -- a host that is itself a product repo "
                                 "stays a single-repo nested install; only a host that tracks no files registers product repos")
        bad = _repo_path_problem(rel, host, _nested_dir_name())
        if bad:
            raise SystemExit(f"{refused}: path {rel!r} {bad}")
        holder = next((r for r in repos if r.get("path") == rel), None)
        if holder is not None:
            raise SystemExit(f"{refused}: {rel}/ is already registered as {holder.get('name')}")
        target = host / rel
        if not _git_work_tree_root(target):
            raise SystemExit(f"{refused}: {target} is not the root of a git work tree "
                             f"({'it does not exist' if not target.exists() else 'git there answers for an enclosing repo, or for none'})")
        name = args.name if args.name is not None else rel.rsplit("/", 1)[-1]
        if not NESTED_REPO_NAME.fullmatch(name):
            raise SystemExit(f"{refused}: name {name!r} must match [A-Za-z0-9._-]+ (pass --name)")
        if any(r.get("name") == name for r in repos):
            raise SystemExit(f"{refused}: the name {name} is already registered (pass another --name)")
        if args.default_branch is not None:
            check = _repo_git(target, "check-ref-format", "--branch", args.default_branch)
            if check is None or check.returncode != 0:
                raise SystemExit(f"{refused}: --default-branch {args.default_branch!r} is not a valid branch name")
            branch = args.default_branch
        else:
            branch = _repo_origin_head(target)
        entry = {"name": name, "path": rel, "default_branch": branch, "commit_convention": None, "rules": _detect_repo_rules(target)}
        repos.append(entry)
        _write_nested_repos(path, data, repos)
        append_event("nested_repo_added", name=name, path=rel, default_branch=branch, rules=entry["rules"], made_multi_repo=not current)
        print(f"repo: added {name} ({rel}/){' -- this install is now multi-repo' if not current else ''} -- written to {shown(path)}")
        ignored = _repo_git(host, "check-ignore", "-q", f"{rel}/")
        visible = ignored is not None and ignored.returncode == 1
        print(f"next: run `sikstack init` on this host: it writes the /{rel}/ exclude line"
              + (f"; until then check reports {name} as visible to the host's git" if visible else ""))
    elif args.remove is not None:
        name = args.remove
        entry = next((r for r in repos if r.get("name") == name), None)
        if entry is None:
            raise SystemExit(f"repo remove: refused -- no registered repo is named {name} "
                             f"(registered: {', '.join(r.get('name', '?') for r in repos) or 'none'}) -- nothing was written")
        holders = _repo_anchor_holders(name)
        if holders:
            raise SystemExit(f"repo remove: refused -- active phase(s) {', '.join(holders)} hold repo_anchors.{name} (their phase scope reads {entry['path']}/); "
                             "finish and archive them first, then re-run -- nothing was written")
        repos = [r for r in repos if r.get("name") != name]
        _write_nested_repos(path, data, repos)
        append_event("nested_repo_removed", name=name, path=entry["path"], made_single_repo=not repos)
        print(f"repo: removed {name} ({entry['path']}/) from the registry -- written to {shown(path)}; the repo and its files are untouched"
              + ("; the registry is empty, so this is a single-repo nested install again" if not repos else ""))
    else:
        name = args.rules if args.rules is not None else args.detect_rules
        entry = next((r for r in repos if r.get("name") == name), None)
        verb = "rules" if args.rules is not None else "detect-rules"
        if entry is None:
            raise SystemExit(f"repo {verb}: refused -- no registered repo is named {name} "
                             f"(registered: {', '.join(r.get('name', '?') for r in repos) or 'none'}) -- nothing was written")
        if args.rules is not None:
            rules = []
            for item in args.set.split(","):
                item = item.strip()
                if item and item not in rules:
                    rules.append(item)
        else:
            target = host / entry["path"]
            if not _git_work_tree_root(target):
                raise SystemExit(f"repo detect-rules: refused -- {target} is not the root of a git work tree -- nothing was written")
            rules = _detect_repo_rules(target)
        entry["rules"] = rules
        _write_nested_repos(path, data, repos)
        append_event("nested_repo_rules_set", name=name, rules=rules, detected=args.detect_rules is not None)
        print(f"repo: {name} rules {'re-detected' if args.detect_rules is not None else 'set'} ({len(rules)}) -- written to {shown(path)}")
        for rule in rules:
            print(f"  {rule}")
    _print_nested_repos(repos)


def _map_repo_anchors(name: str, repos: list) -> None:
    """`repo map-anchors <repo>` (P40 S2 §22 step 7, §25): a converted install's phases
    carry `host_anchors` that are really commits of the old single repo, now registered as `<repo>`.
    Per phase, active and archived: `repo_anchors.<repo>` = {created, branch: null, review_pass,
    review_base} (review_base = the frozen `host_anchors.review_base` if any, else `created` once the
    review passed, which reproduces the old `created..review_pass` exactly), and `host_anchors`
    becomes {}. Skipped, untouched and said why: already mapped; in flight on its own branch (its
    truth lives there); no host_anchors shas; shas that are not commits in `<repo>` (a downstream
    phase's case: the host's empty commit). Writes phase.json files only and never commits; a re-run maps nothing.

    P55 (v97): the same pass maps the PR records. A per-repo install records `pr.branches[].repo: null`
    (its one repo); a multi-repo host's validate wants a name. So, when the marker's `converted_from`
    names `<repo>` (the conversion's own repo, never a guess on any other host), every null `repo` in
    every phase becomes `<repo>`, nothing else in the record changes, and a phase in flight on its own
    branch is skipped the same way. The installer's --to-multi-repo runs this before its --update's
    closing validate."""
    refused = "repo map-anchors: refused -- nothing was written"
    repo = next((r for r in repos if r.get("name") == name), None)
    if repo is None:
        raise SystemExit(f"{refused}: no registered repo is named {name} (registered: {', '.join(r.get('name', '?') for r in repos) or 'none'})")
    rpath, why = _phase_repo_path(repo, {})
    if rpath is None:
        raise SystemExit(f"{refused}: {why}")
    converted = NESTED.get("converted_from") if NESTED is not None and isinstance(NESTED.get("converted_from"), list) else []
    pr_owner = any(isinstance(c, dict) and c.get("repo") == name for c in converted)
    pdirs = [(d, False, d / "phase.json") for d in phase_dirs()]
    # Archived: on disk, or a linked checkout's evicted ones read through the cache (hydrated before a write).
    pdirs += [(ARCHIVED / name, True, readable) for name, readable in cold_archived_phase_files() if readable is not None]
    mapped, skipped, pr_mapped, pr_skipped = [], 0, [], 0
    for pdir, archived, readable in pdirs:
        try:
            data = read_json(readable)
        except (OSError, ValueError) as exc:
            print(f"{pdir.name}: skipped: phase.json cannot be read ({exc})")
            skipped += 1
            continue
        pid = f"{data.get('id', pdir.name)}{' (archived)' if archived else ''}"
        host = data.get("host_anchors") if isinstance(data.get("host_anchors"), dict) else {}
        shas = {k: v for k, v in host.items() if k in HOST_ANCHOR_KEYS and isinstance(v, str) and v}
        held = data.get("repo_anchors") if isinstance(data.get("repo_anchors"), dict) else {}
        execution = data.get("execution") if isinstance(data.get("execution"), dict) else {}
        in_flight = None
        if execution.get("worktree") or execution.get("host_worktree"):
            in_flight = (f"in flight on its own branch ({execution.get('branch') or execution.get('worktree')}): "
                         "its phase.json's truth lives there -- map it after it merges")
        reason = None
        if name in held:
            reason = f"already holds repo_anchors.{name}"
        elif in_flight:
            reason = in_flight
        elif not shas:
            reason = "holds no host_anchors shas"
        else:
            bad = [f"{k}={v[:7]}" for k, v in shas.items() if not _rev_parse(v, cwd=rpath)]
            if bad:
                reason = f"host_anchors {', '.join(bad)} not a commit in {name} (a host commit, or another repo's) -- left untouched"
        changed = False
        if reason:
            print(f"{pid}: skipped: {reason}")
            skipped += 1
        else:
            created, passed = shas.get("created"), shas.get("review_pass")
            entry = {"created": created, "branch": None, "review_pass": passed,
                     "review_base": shas.get("review_base") or (created if passed else None)}
            data["host_anchors"] = {}
            _with_repo_anchors(data, {name: entry})
            changed = True
            mapped.append(data.get("id", pdir.name))
            print(f"{pid}: mapped: repo_anchors.{name} = created {(created or 'null')[:7]}, review_pass {(passed or 'null')[:7]}, "
                  f"review_base {(entry['review_base'] or 'null')[:7]}; host_anchors = {{}}")
        pr = data.get("pr") if isinstance(data.get("pr"), dict) else {}
        branches = pr.get("branches") if isinstance(pr.get("branches"), list) else []
        nulls = [i for i, b in enumerate(branches) if isinstance(b, dict) and "repo" in b and b["repo"] is None]
        if nulls and (in_flight or not pr_owner):
            why = in_flight or (f"this host was not converted from {name} (converted_from names "
                                f"{', '.join(str(c.get('repo')) for c in converted if isinstance(c, dict)) or 'no repo'}), "
                                "so a null repo is not its to claim -- left untouched")
            print(f"{pid}: pr: skipped {len(nulls)} record(s) with repo null: {why}")
            pr_skipped += len(nulls)
        elif nulls:
            for i in nulls:
                branches[i]["repo"] = name
                print(f"{pid}: pr: mapped pr.branches[{i}].repo null -> {name} (branch {branches[i].get('branch')})")
            pr_mapped.append(data.get("id", pdir.name))
            changed = True
        if changed:
            if archived:
                cold_hydrate(pdir / "phase.json")  # an evicted one back in place: the commit puts it on its rev
            write_json(pdir / "phase.json", data)
    if mapped:
        append_event("nested_repo_anchors_mapped", repo=name, phases=mapped)
    if pr_mapped:
        append_event("nested_repo_pr_mapped", repo=name, phases=pr_mapped)
    print(f"repo map-anchors {name}: mapped {len(mapped)}, skipped {skipped} of {len(pdirs)} phase(s); "
          f"pr records: mapped in {len(pr_mapped)} phase(s), skipped {pr_skipped}"
          + (" -- phase.json files written; commit them in the nested repo" if mapped or pr_mapped else " -- nothing written"))


def _write_nested_repos(path: Path, data: dict, repos: list) -> None:
    """Write the registry back through the same validate-then-write path `repo convention` uses;
    an emptied registry drops the key, so the marker reads as the single-repo one it now is."""
    if repos:
        data["repos"] = repos
    else:
        data.pop("repos", None)
    problems = nested_marker_problems(data)
    if problems:  # never write a marker validate would reject
        raise SystemExit(f"repo: refused -- the result would be malformed: {'; '.join(problems)}")
    write_json(path, data)
    project_facts_mirror(data)
    refresh_host_block(repos)
    for problem in host_block_problems:
        print(f"warning: {problem}")
