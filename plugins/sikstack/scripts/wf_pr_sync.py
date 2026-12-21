"""The PR after its draft opened (P52): `pr sync`, `pr team`, gh, and the open-PR hints and items."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

from wf_store import ROOT, shown, WORKFLOW_CMD
from wf_model import _one_line, nested_repos, now_iso, read_json
from wf_stamp import write_json
from wf_ids import append_event
from wf_gitio import _git
from wf_select import phase_acceptance
from wf_section import rebuild_index_and_state
from wf_phases import require_phase

from wf_repo_base import _repo_default_branch
from wf_pr import (
    _ensure_pr, phase_pr, _pr_diff_ref, _pr_entry_path, _pr_label, _pr_one_repo, _pr_shown_base, _pr_target,
)
from wf_pr_rules import pr_rules_problems, _pr_rules_source, _pr_rules_write, pr_team_mode


# The names this module calls in a module above it. It never imports that module: the entry (workflow.py) binds
# each name here before any command runs.
SEAMS = {
    "wf_cloud_checkout": (
        'cloud_leased_elsewhere',
    ),
}


# --- the PR after its draft opened (P52): pr sync, pr team, pr_open=, the archive hold -----------------
#
# `pr sync` and `pr team` are the engine's only network reads, both through the GitHub CLI and read-only
# (`gh pr view`, a GET `gh api`); the orchestrator runs them. Nothing else calls the network: `next`, the
# resume card and the archive hold read only what pr sync last recorded on each branch entry.

PR_GH_TIMEOUT = 30  # seconds per gh call
PR_SYNC_FIELDS = "state,isDraft,mergedAt,mergeCommit,baseRefName,headRefOid,reviewDecision,updatedAt,comments,mergeable"
MERGE_SHA_RE = re.compile(r"[0-9a-f]{40}")  # a merge commit's full sha, as GitHub gives mergeCommit.oid
PR_DRAFT_FIELDS = "headRefOid,updatedAt,comments"
PR_DRAFT_KEYS = ("head", "updated_at", "comments")
PR_TEAM_SHOWN_LOGINS = 5


def _json_or_none(text):
    try:
        return json.loads(text or "")
    except ValueError:
        return None


def _pr_draft_state(view: dict) -> dict:
    """The draft's state in a `gh pr view --json` answer: its head, updatedAt and comment count."""
    comments = view.get("comments")
    return {"head": view.get("headRefOid") or None, "updated_at": view.get("updatedAt") or None,
            "comments": len(comments) if isinstance(comments, list) else None}


def _pr_since_draft(entry: dict, view: dict, draft_only: bool = True) -> str:
    """`yes` when the PR still matches the draft's recorded state, `no` when not, `unknown` with none recorded.
    Once the PR is Ready (`draft_only` off) updatedAt is skipped: the Ready flip itself moves it."""
    if not entry.get("head"):
        return "unknown"
    now = _pr_draft_state(view)
    keys = PR_DRAFT_KEYS if draft_only else ("head", "comments")
    return "yes" if all(now[k] == entry.get(k) for k in keys) else "no"


def _gh(argv: list, cwd=None, ok=(0,)):
    """`(stdout, None)` for a `gh <argv>` that exited with a code in `ok`, else `(None, why)` -- why naming the cause and
    the fix (install gh, gh auth login, the network). Never raises; never writes anything to GitHub (callers pass reads)."""
    exe = shutil.which("gh")
    if exe is None:
        return None, "gh (the GitHub CLI) is not installed or not on PATH -- install it (https://cli.github.com), then gh auth login"
    try:
        proc = subprocess.run([exe, *argv], cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=PR_GH_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, f"gh {argv[0]} timed out after {PR_GH_TIMEOUT}s -- check the network, then re-run"
    except OSError as exc:
        return None, f"gh could not run ({_one_line(str(exc))}) -- reinstall it (https://cli.github.com)"
    if proc.returncode not in ok:
        detail = _one_line((proc.stderr or proc.stdout or "").strip()) or f"exit {proc.returncode}"
        low = detail.lower()
        if "auth login" in low or "not logged" in low or "authentication" in low or "http 401" in low:
            return None, f"gh is not authenticated ({detail}) -- run gh auth login, then re-run"
        return None, f"gh {argv[0]} failed: {detail}"
    return proc.stdout, None


def _pr_gh_state(view: dict):
    """The lifecycle state for a `gh pr view --json` answer, or None when it is not one GitHub gives:
    MERGED -> merged, CLOSED -> closed, OPEN and isDraft -> draft, OPEN -> ready."""
    state = view.get("state")
    if state == "MERGED":
        return "merged"
    if state == "CLOSED":
        return "closed"
    if state == "OPEN":
        return "draft" if view.get("isDraft") is True else "ready"
    return None


def _pr_view(entry: dict, data: dict):
    """`(view, None)` from one read-only `gh pr view <url> --json PR_SYNC_FIELDS`, else `(None, why)`."""
    out, why = _gh(["pr", "view", entry["url"], "--json", PR_SYNC_FIELDS], cwd=_pr_entry_path(entry, data))
    view = _json_or_none(out) if why is None else None
    if why is None and not (isinstance(view, dict) and _pr_gh_state(view)):
        why = f"gh pr view answered something that is not a PR's state ({_one_line((out or '').strip())[:120] or 'empty'})"
    return (view, None) if why is None else (None, why)


def _pr_apply_view(entry: dict, view: dict, now: str) -> str:
    """Record one read on its entry: state, synced_at, merged_at, ready_at the first time it reads ready or merged
    (cleared when it reads a draft again, so the next Ready flip is stamped: wf_ci's runless bound counts from it),
    and (0.40.0) merge_sha, the merge commit, when it reads merged with a mergeCommit.oid of 40 hex digits (any other
    value is never written; an entry read not merged keeps no merge_sha key)."""
    state = _pr_gh_state(view)
    merged_at = view.get("mergedAt") if isinstance(view.get("mergedAt"), str) and view.get("mergedAt").strip() else None
    entry.update({"state": state, "synced_at": now, "merged_at": merged_at})
    commit = view.get("mergeCommit")
    oid = commit.get("oid") if isinstance(commit, dict) else None
    if state == "merged" and isinstance(oid, str) and MERGE_SHA_RE.fullmatch(oid):
        entry["merge_sha"] = oid
    elif state != "merged":
        entry.pop("merge_sha", None)
    if state == "draft" or not entry.get("ready_at"):
        entry["ready_at"] = now if state in ("ready", "merged") else None
    return state


def cmd_pr_sync(args: argparse.Namespace) -> None:
    """Read each recorded PR's lifecycle from GitHub (`gh pr view <url> --json ...`, read-only) and record it
    on its branch entry (`_pr_apply_view`); print whether it is unchanged since the draft pr record read.
    All or nothing: any gh failure writes nothing and exits non-zero. A phase leased to another checkout (P130-3g): the
    same reads and lines, nothing written, and a line naming that checkout as the one that records them."""
    pdir = require_phase(args.phase)
    data = read_json(pdir / "phase.json")
    repos = nested_repos()
    if args.repo and not repos:
        raise SystemExit("pr sync --repo: refused -- a multi-repo host only; a single-repo host or a root install has one repo: drop --repo")
    if "pr" in data and phase_pr(data) is None:
        _ensure_pr(data)  # raises on a malformed block: never read or overwrite it
    block = phase_pr(data)
    entries = block["branches"] if block else []
    if not entries:
        print(f"pr_sync=none (phase {args.phase} records no PR branch) -- nothing to read")
        return
    hits = [e for e in entries if (args.repo is None or e.get("repo") == args.repo) and (args.branch is None or e.get("branch") == args.branch)]
    if not hits:
        asked = f"{args.repo or _pr_one_repo()}:{args.branch}" if args.branch else args.repo
        raise SystemExit(f"pr sync: no recorded PR branch matches {asked} (recorded: {', '.join(_pr_label(e) for e in entries)}) -- nothing was written")
    read = []
    for entry in hits:
        if not entry.get("url"):
            continue
        view, why = _pr_view(entry, data)
        if why is not None:
            raise SystemExit(f"pr sync: {_pr_label(entry)} ({entry['url']}): {why} -- nothing was written")
        read.append((entry, view, _pr_gh_state(view)))
    now = now_iso()
    lines = []
    for entry in hits:
        if not entry.get("url"):
            lines.append(f"pr_sync={_pr_label(entry)} state=unopened")
            continue
        _e, view, _s = next(r for r in read if r[0] is entry)
        state = _pr_apply_view(entry, view, now)
        gh_base = view.get("baseRefName") or "none"
        head = (view.get("headRefOid") or "")[:7] or "none"
        review = view.get("reviewDecision") or "none"
        lines.append(f"pr_sync={_pr_label(entry)} state={state} base={gh_base} head={head} review={review} merged_at={entry['merged_at'] or 'none'}")
        lines.append(f"unchanged_since_draft={_pr_since_draft(entry, view, state == 'draft')} pr={_pr_label(entry)}")
        recorded = _pr_shown_base(entry, data)
        if view.get("baseRefName") and view["baseRefName"] != recorded:
            lines.append(f"pr_sync_base={_pr_label(entry)} recorded={recorded} github={view['baseRefName']} -- GitHub's base differs from the "
                         f"record (advisory; nothing re-recorded): when GitHub's is right, {WORKFLOW_CMD} pr branch {args.phase}"
                         f"{' --repo ' + entry['repo'] if entry.get('repo') else ''} --name {entry.get('branch')} --base {view['baseRefName']}")
    holder = cloud_leased_elsewhere(args.phase, data)
    if holder:  # P130-3g: a phase leased to another checkout is that checkout's to write; here pr sync is a read
        for line in lines:
            print(line)
        print(f"pr_sync_recorded=no -- phase {args.phase} is leased to checkout {holder}, so this checkout wrote nothing; "
              f"that checkout records it (its own pr sync {args.phase}, or close {args.phase})")
        return
    if read:
        write_json(pdir / "phase.json", data)
        append_event("pr_synced", phase=args.phase,
                     entries=[{"repo": e.get("repo"), "branch": e.get("branch"), "state": st} for e, _v, st in read])
        rebuild_index_and_state()
    for line in lines:
        print(line)


def _pr_origin_repo(path: Path):
    """`(host, "owner/repo")` parsed from the `origin` remote's URL (https, ssh or scp-like form), or None. No network."""
    proc = _git(["remote", "get-url", "origin"], cwd=path, check=False)
    url = proc.stdout.strip() if proc.returncode == 0 else ""
    m = (re.fullmatch(r"(?:https?|ssh|git)://(?:[^@/]+@)?([^/:]+)(?::\d+)?/([^/]+)/([^/]+?)(?:\.git)?/?", url)
         or re.fullmatch(r"(?:[^@/]+@)?([^/:]+):([^/]+)/([^/]+?)(?:\.git)?/?", url))
    return (m.group(1), f"{m.group(2)}/{m.group(3)}") if m else None


def _pr_people(identities: list) -> int:
    """How many people a list of `(name, email)` identities is, merged loosely: two identities sharing a
    (case-folded) name or email are one person."""
    parent = list(range(len(identities)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    first = {}
    for i, (name, email) in enumerate(identities):
        for key in (("n", name.strip().casefold()), ("e", email.strip().casefold())):
            if not key[1]:
                continue
            if key in first:
                parent[find(i)] = find(first[key])
            else:
                first[key] = i
    return len({find(i) for i in range(len(identities))})


def _pr_is_bot(name: str, email: str) -> bool:
    """A service identity, never a person: a `[bot]` name or address, or a GitHub service address
    (`noreply@github.com`, `*@noreply.github.com`) that is not a user's `*@users.noreply.github.com`."""
    name, email = name.strip().casefold(), email.strip().casefold()
    if name.endswith("[bot]") or "[bot]@" in email:
        return True
    return email.endswith("noreply.github.com") and not email.endswith("@users.noreply.github.com") or email == "noreply@github.com"


def _pr_team_detect(target: dict) -> dict:
    """Read-only evidence for solo or team in one repo: the collaborators API where it answers (it needs
    write access, so a refusal or a missing gh makes it `unavailable`, never an error) and the distinct
    non-bot commit authors on the default branch. Detected `team` when either shows more than one
    person, `solo` when every source that answered shows exactly one, else `unknown`."""
    path = target["path"]
    logins = None
    origin = _pr_origin_repo(path)
    if origin is not None:
        host, slug = origin
        argv = ["api", f"repos/{slug}/collaborators", "--paginate", "--jq", ".[].login"]
        if host != "github.com":
            argv[1:1] = ["--hostname", host]
        out, why = _gh(argv, cwd=path)
        if why is None:
            logins = sorted({ln.strip() for ln in out.splitlines() if ln.strip() and not ln.strip().casefold().endswith("[bot]")}, key=str.casefold)
    authors = None
    default = _repo_default_branch(path, target.get("default"))
    ref = _pr_diff_ref(path, default)[0] if default else None
    if ref:
        proc = _git(["log", ref, "--format=%aN%x09%aE"], cwd=path, check=False)
        if proc.returncode == 0:
            idents = set()
            for ln in proc.stdout.splitlines():
                name, _tab, email = ln.partition("\t")
                if (name.strip() or email.strip()) and not _pr_is_bot(name, email):
                    idents.add((name, email))
            authors = _pr_people(sorted(idents)) if idents else None
    counts = [n for n in ((len(logins) if logins else None), authors) if n]
    detected = "team" if any(n > 1 for n in counts) else "solo" if counts else "unknown"
    if logins is not None:
        shown_logins = ", ".join(logins[:PR_TEAM_SHOWN_LOGINS]) + (f" +{len(logins) - PR_TEAM_SHOWN_LOGINS} more" if len(logins) > PR_TEAM_SHOWN_LOGINS else "")
        collab = f"collaborators: {len(logins)}" + (f" ({shown_logins})" if logins else "")
    else:
        collab = "collaborators: unavailable"
    return {"detected": detected, "evidence": f"{collab}; authors: {authors if authors else 'unavailable'}"}


def cmd_pr_team(args: argparse.Namespace) -> None:
    """Bare: detect, read-only, whether a repo's PRs are a solo owner's or a team's, beside what is recorded.
    `--record solo|team --evidence "..."` (the orchestrator's, after the operator's word): record it in the PR
    rules record's `ownership` list, replacing that repo's earlier record."""
    repos = nested_repos()
    if args.record is None:
        if args.evidence is not None:
            raise SystemExit("pr team --evidence belongs to --record solo|team")
        target = _pr_target({}, args.repo, "pr team")
        found = _pr_team_detect(target)
        recorded = pr_team_mode(target["repo"]) or "none"
        print(f"pr_team={target['label']} recorded={recorded} detected={found['detected']} evidence=\"{found['evidence']}\"")
        return
    if repos:
        names = [r["name"] for r in repos]
        if not args.repo:
            raise SystemExit(f"pr team --record: this multi-repo host needs --repo <name> (registered: {', '.join(names)}) -- nothing was written")
        if args.repo not in names:
            raise SystemExit(f"pr team --record --repo {args.repo}: no registered repo has that name (registered: {', '.join(names)}) -- nothing was written")
    elif args.repo:
        raise SystemExit("pr team --repo: refused -- a multi-repo host only; a single-repo host or a root install has one repo: drop --repo")
    evidence = _one_line(args.evidence or "")
    if not evidence:
        raise SystemExit("pr team --record needs --evidence \"<what showed it: the detection line, the operator's word>\" -- nothing was written")
    raw, where = _pr_rules_source()
    if raw == "unreadable" or (raw is not None and pr_rules_problems(raw)):
        raise SystemExit(f"pr team --record: {where} is malformed; fix it first (run: {WORKFLOW_CMD} check --no-rebuild) -- nothing was written")
    record = dict(raw) if raw is not None else {"decided": []}
    repo = args.repo or None
    old = [o for o in (record.get("ownership") or []) if o.get("repo") == repo]
    entry = {"repo": repo, "mode": args.record, "evidence": evidence, "at": now_iso()}
    record["ownership"] = [o for o in (record.get("ownership") or []) if o.get("repo") != repo] + [entry]
    path = _pr_rules_write(record, "pr team --record")
    append_event("pr_team_recorded", repo=repo, mode=args.record)
    label = repo or _pr_one_repo()
    print(f"pr_team={label} recorded={args.record} evidence=\"{evidence}\"")
    print(f"pr team: {'replaced' if old else 'recorded'} -- {label} is {args.record} ({shown(path)})")


def _pr_open_entries(phase: dict) -> list:
    """A phase's recorded PRs that are still open business: the entries with a URL whose `state` is not
    merged, in an unwaived `pr` block. Empty for a phase without a block (pre-P51), a waived one, or all merged.
    Intentionally keeps `state=closed` so `next` and archive holds never drop a closed-unmerged PR silently;
    `phase reopen` and `review --verdict changes_requested` exclude `state=closed` so fix rounds never push to one."""
    block = phase_pr(phase)
    if block is None or isinstance(block.get("waived"), dict):
        return []
    return [e for e in block["branches"] if e.get("url") and e.get("state") != "merged"]


def _pr_open_hint(phase_id: str, phase: dict, entry: dict, short: bool = False) -> str:
    """What to do about one open PR of a done phase, never from the network: the close (the pr skill's) is
    due on an accepted gate; a waived gate's draft waits on the operator's word `close`; a ready PR waits on
    the team's merge (a solo repo: the close's merge is due); a closed-unmerged one holds archiving."""
    state = entry.get("state")
    acceptance = phase_acceptance(phase)
    accepted = bool(acceptance and acceptance.get("required") is True and acceptance.get("cleared_at"))
    mode = pr_team_mode(entry.get("repo"))
    sync = f"pr sync {phase_id}"
    if state == "closed":
        return ("closed unmerged" if short else
                f"closed without merging: reopen it on GitHub and {sync}, or phase archive {phase_id} (archived with advice)")
    if state == "ready":
        if mode == "solo":
            return "solo: merge due" if short else f"solo repo: the close's merge is due (close {phase_id})"
        if short:
            return "awaiting the team's merge"
        return f"waiting on the team's merge ({sync} sees it land" + (")" if mode == "team" else "; solo or team unrecorded: pr team)")
    # draft, or never synced
    if accepted:
        return "close due" if short else f"the close is due (close {phase_id})"
    return ("the operator's word close" if short else
            f"a waived-gate draft: the operator's word `close` runs close {phase_id}")


def pr_open_items(phases: list) -> list:
    """`[(phase_id, phase, entry)]` for every done phase (phase.json data, as all_active_phases or read_json
    gives it) with an open PR (`_pr_open_entries`), in the order given."""
    items = []
    for phase in phases:
        if isinstance(phase, dict) and phase.get("status") == "done":
            items.extend((phase.get("id"), phase, e) for e in _pr_open_entries(phase))
    return items


def pr_open_lines(index: dict) -> list:
    """`next`'s `pr_open=<P> <label> state=<s|unsynced> url=<url> -- <hint>` lines, one per open PR of every
    done, unarchived active phase (read from index.json's active_phases and each phase.json). Never the network."""
    phases = []
    for p in index.get("active_phases", []):
        if p.get("status") != "done":
            continue
        try:
            phases.append(read_json(ROOT / p["path"] / "phase.json"))
        except (OSError, ValueError, KeyError):
            continue
    return [f"pr_open={pid} {_pr_label(e)} state={e.get('state') or 'unsynced'} url={e.get('url')} -- {_pr_open_hint(pid, ph, e)}"
            for pid, ph, e in pr_open_items(phases)]
