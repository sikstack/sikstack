"""The guard's hold on an unpassed phase's PR, below guard.py. A phase is held while `phase new` stamped it `pass_record`
and its review has not passed. Its work is not pushed, nor its PR opened, before scripts/wf_record.py lets the tip go (R0
to R2: a review's record at that tip and, before the phase's last review, the operator's accept of it); until the pass a
PR opens only as a draft and is not made Ready or merged. A push to a full path in a temp folder, written in the call,
reaches no one and passes.

Its work is a recorded PR branch or a branch of its worktree set, by name, and any push from that set whose commit holds
the phase's own (_entries). From the phase's checkout (its worktree set, or a plain one with its recorded branch checked
out), a push onto its base or the repo's default branch waits for the pass, whatever a review says: that is the merge. A
branch the guard cannot read is the one checked out, and a push or a draft there after a call in the same command that
commits or moves a branch (CHANGES) is refused: it passes in a call of its own. In a plain checkout the operator's
branches and the phase's are not told apart, so an unrecorded branch there gets one line of advice. The workspace is the
nearest `.sikstack/` above the folder the call runs in, else the session's; a phase with a worktree on this disk is read
there. Only the repo a call sends or names is judged: another repo's commits and findings, or its PR of the same number,
hold nothing, but once a later review's record is written each repo in it waits for the accept of that review. From a
folder the guard cannot read, a push or a draft is judged by the branch it names, in every repo where the phase has one
of that name.

A branch of a phase the operator ended as it stood (`phase archive <P> --force --words`) stays held, by its name in its
repo alone, until `phase restore <P>` brings the phase back or another phase records the branch: the engine lists those
branches in works/index.json (_ended), and scripts/wf_ended_hold.py judges them.

It fails open: an unreadable workspace, a missing module, a legacy phase (no stamp) and, for a push or a draft, a phase
with no product file pass. Its limits: a held PR that `pr record` has not recorded is known by its branch alone, so a
Ready or merge naming it by URL or number passes, as does one naming its repo by an old name; from any other checkout or
clone the phase's commit passes under another name, onto the base branch (a local merge of its branch pushed from there
too) and after a command that switched to its branch, made it or committed to it first; so does, from anywhere, a push
after a commit made by a script, an alias or a git command CHANGES does not name, one whose unreadable branch is not the
one checked out, one to a target only git's configuration names, one from a folder the same command makes, and, from a
folder the guard cannot read, one under another name after a commit in the same command, or a push or a draft that names
no branch the guard can read: it is judged in the session's folder, which on a host with several repos may be another
repo."""
from __future__ import annotations

import collections
import fnmatch
import json
import os
import re
import subprocess
import sys

from guard_shell import _base, _calls, _engine_args, _git_parts, _known, _refuse, _temp_remote, WORD


# ------------------------------------------------------------------------------------- the pass-record hold (P125)

RECORD_REL = "topics/review-record.json"  # scripts/wf_record.py's RECORD_REL, named before the import
# git push's options that take their value as the next token (`git push -h`); of its short options only -o takes one
PUSH_VALUE_OPTS = ("--push-option", "--receive-pack", "--exec", "--repo", "--recurse-submodules")
ALL_BRANCHES = object()
# The calls that make a commit or move a branch: what a push after them in the same command sends cannot be read yet. A
# checkout or reset with a path written after its `--` moves none, whatever its options (git refuses the two together)
CHANGES = re.compile(r"(?:git (?:commit(?! --dry-run(?: |$))|merge|rebase|cherry-pick|revert|am|pull|switch"
                     r"|(?:reset|checkout)(?!.* -- [^$ ])|update-ref|branch(?= (?:[^-]|-[fmMcC]\b)))|gh pr checkout"
                     r"|sikstack pr (?:base-in|branch))(?: |$)")
PHASES = os.path.join("works", "phases", "active")
STARTED = ("in_progress", "in_review", "pending", "blocked")
# A phase the hold covers: where its records are, its host and repos ({name: (host-relative path, real path)}), its _entries
Held = collections.namedtuple("Held", "pid pdir data ws host repos entries")
INDEX = os.path.join("works", "index.json")
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
OUTSIDE = "The operator's own `!` command is outside this hook."


def _git_out(args: list, cwd):
    """A read-only git call's stripped stdout in `cwd`, or None (a failure, a timeout, no git)."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
    try:
        p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=5, env=env)
    except Exception:  # noqa: BLE001
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _toplevel(location):
    top = _git_out(["rev-parse", "--show-toplevel"], location)
    return os.path.realpath(top) if top else None


def _branch_at(location):
    return _git_out(["symbolic-ref", "-q", "--short", "HEAD"], location) or None


def _workspace(start):
    """The nearest `.sikstack/` (with works/phases/active/, which git drops when it is empty, or works/index.json) at or
    above `start`, or None."""
    p = os.path.realpath(start)
    while True:
        cand = os.path.join(p, ".sikstack")
        if os.path.isdir(os.path.join(cand, PHASES)) or os.path.isfile(os.path.join(cand, INDEX)):
            return cand
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _host_and_repos(ws: str):
    """(host root, {repo name: (host-relative path, real path)}): the marker's host_root and its registry (or the
    linked checkout's works/project.json)."""
    marker = _read_json(os.path.join(ws, ".agentic-nested.json")) or {}
    root = marker.get("host_root")
    host = os.path.realpath(os.path.join(ws, root)) if isinstance(root, str) and root.strip() and not os.path.isabs(root) \
        else os.path.dirname(ws)
    repos = {}
    for r in _registry(ws):
        if isinstance(r.get("name"), str) and isinstance(r.get("path"), str) and r["path"].strip():
            repos[r["name"]] = (r["path"].strip("/"), os.path.realpath(os.path.join(host, r["path"])))
    return host, repos


def _registry(ws: str) -> list:
    """The registered repos (objects): the marker's, or the linked checkout's works/project.json."""
    regs = (_read_json(os.path.join(ws, ".agentic-nested.json")) or {}).get("repos")
    if not isinstance(regs, list) or not regs:
        regs = (_read_json(os.path.join(ws, "works", "project.json")) or {}).get("repos")
    return [r for r in regs if isinstance(r, dict)] if isinstance(regs, list) else []


def _held_phases(ws) -> list:
    """The Held phases of a workspace (None: none): active, stamped pass_record, the review not passed. One whose worktree
    is on this disk is read there: this checkout's copy of it is old. In a phase's worktree no other phase has its plain
    checkout. A phase.json that cannot be read is skipped."""
    out, in_set = [], False
    for name in sorted(os.listdir(os.path.join(ws, PHASES))) if ws and os.path.isdir(os.path.join(ws, PHASES)) else []:
        at, data = ws, _read_json(os.path.join(ws, PHASES, name, "phase.json"))
        execution = (data or {}).get("execution")
        tree = execution.get("worktree") if isinstance(execution, dict) else None
        own = _read_json(os.path.join(tree, PHASES, name, "phase.json")) if isinstance(tree, str) else None
        if own is not None:
            at, data = os.path.realpath(tree), own
            in_set = in_set or at == os.path.realpath(ws)
        review = (data or {}).get("review")
        if data is None or not data.get("pass_record") or isinstance(review, dict) and review.get("status") == "pass":
            continue
        host, repos = _host_and_repos(at)
        pid = data["id"] if isinstance(data.get("id"), str) else name
        out.append(Held(pid, os.path.join(at, PHASES, name), data, at, host, repos,
                        _entries(data, host, repos, "set" if own is not None else None if tree else "plain")))
    return [h._replace(entries=[e for e in h.entries if e["place"] != "plain"]) for h in out] if in_set else out


def _entries(data: dict, host: str, repos: dict, place) -> list:
    """What holds a phase's work, each {repo, branch, base, at: its checkout's real path, place}: its recorded PR branches
    (place None), then its worktree set's checkouts (`set`, with their branches) or, for a started phase with no worktree,
    every checkout of the workspace (`plain`, no branch)."""
    pr, execution = data.get("pr"), data.get("execution")
    rows = pr.get("branches") if isinstance(pr, dict) else None
    out = [dict(e, place=None) for e in rows if isinstance(e, dict) and isinstance(e.get("branch"), str)] \
        if isinstance(rows, list) else []
    if place == "set" and isinstance(execution, dict):
        more = execution.get("repos") if isinstance(execution.get("repos"), dict) else {}
        out.append({"repo": None, "branch": execution.get("host_branch"), "base": execution.get("host_base"), "place": place})
        out += [{"repo": name, "branch": r.get("branch"), "base": r.get("base"), "place": place} for name, r in more.items()]
    elif place == "plain" and data.get("status") in STARTED:
        out += [{"repo": name, "branch": None, "place": place} for name in (None, *repos)]
    for e in out:
        e["at"] = host if e.get("repo") is None else repos[e["repo"]][1] if e["repo"] in repos else None
    return out


def _same_repo(at, location) -> bool:
    """True when `location` is in the repo checked out at `at`, a linked worktree of it included (`at` unknown: True)."""
    if at is None or _toplevel(location) == at:
        return True
    ours, theirs = (_git_out(["rev-parse", "--git-common-dir"], p) for p in (at, location))
    return None not in (ours, theirs) and \
        os.path.realpath(os.path.join(at, ours)) == os.path.realpath(os.path.join(location, theirs))


def _ended(ws) -> list:
    """The branches still held after their phase was ended as it stood: works/index.json's `held_branches` (scripts/
    wf_section.py's held_branches builds it), each {phase, since, repo, branch, url, at: its repo's checkout, or None for a
    repo not registered here}. [] with no such key."""
    rows = (_read_json(os.path.join(ws, INDEX)) or {}).get("held_branches") if ws else None
    if not isinstance(rows, list) or not rows:
        return []
    host, repos = _host_and_repos(ws)
    return [dict(r, at=host if r.get("repo") is None else repos.get(r["repo"], (None, None))[1])
            for r in rows if isinstance(r, dict) and isinstance(r.get("branch"), str) and r["branch"]
            and isinstance(r.get("repo"), (str, type(None)))]


def _ended_hold():
    """scripts/wf_ended_hold.py, loaded only for a workspace where _ended lists a branch."""
    sys.path.insert(0, SCRIPTS)
    import wf_ended_hold  # noqa: E402 - a missing module fails open (decide_hold)
    return wf_ended_hold


def _read_refusals(held, at, tip: str, named: bool = True):
    """wf_record's refusals for the one repo a push or a draft sends, the one checked out at `at`, read at `tip`: the range
    `phase scope` reads (base = the engine's base rule, wf_record_git.resolve_base, from the phase's anchor; files = the
    product files base..tip). None when the record does not apply: no product file in it or, for a commit not `named` by
    a branch of the phase, none of the phase's own commits."""
    sys.path.insert(0, SCRIPTS)
    import wf_record  # noqa: E402 - the validator; a missing module fails open (the caller's except)
    import wf_record_git  # noqa: E402
    from pathlib import Path
    data, repos = held.data, {"host": ("", held.host), **held.repos}  # {name: (its folder in the host, its checkout)}
    name, folder = next(((n, rel) for n, (rel, path) in repos.items() if path == at), (None, ""))
    anchors = data.get("repo_anchors") if isinstance(data.get("repo_anchors"), dict) else {}
    anchor = data.get("host_anchors") if name == "host" else anchors.get(name)
    if not isinstance(anchor, dict) or "created" not in anchor or _toplevel(at) != at:
        return None
    default = next((r.get("default_branch") for r in _registry(held.ws) if r.get("name") == name), None)
    spec = ["."] if name != "host" else [".", *(f":(exclude){rel}" for rel in (
        os.path.relpath(os.path.realpath(held.ws), at), *(rel for rel, _path in held.repos.values())))]

    def base_at(commit):
        return wf_record_git.resolve_base(at, anchor.get("created"), default, head=commit)["base"] if commit else None

    own = _git_out(["rev-parse", "--verify", "-q", "HEAD^{commit}"], at)
    if not named and tip != own:
        shared, start = _git_out(["merge-base", own, tip], at) if own else None, base_at(own)
        if not shared or not start or wf_record_git.is_ancestor(at, shared, start):
            return None
    base = base_at(tip)
    listed = _git_out(["diff", "--name-only", "--relative", "--no-color", base, tip, "--", *spec], at) if base else None
    files = [f for f in (listed or "").splitlines() if f.strip()]
    if not files:
        return None
    rec, bad = wf_record.load(Path(held.pdir) / wf_record.RECORD_REL)
    if bad:
        return [f"R0: {wf_record.RECORD_REL} {bad}"]
    acceptance = data.get("acceptance")
    ranges = wf_record_git.scope_ranges([{"name": name, "cwd": at, "base": base, "head": tip, "files": files,
                                          "prefix": folder and folder + "/"}])
    return wf_record.check(rec, phase=held.pid, pdir=Path(held.pdir), ranges=ranges, repos=repos, draft=True,
                           slices=wf_record.phase_slices(Path(held.pdir)),
                           required_gate=isinstance(acceptance, dict) and acceptance.get("required") is True)


def _push_targets(args: list, location):
    """[(branch, source)] a `git push` with these arguments updates (ALL_BRANCHES for --all/--branches/--mirror; [] for a
    delete, a dry run or tags alone). No refspec: the current branch. `@` is HEAD, and so is a word the guard cannot
    read (a `$` left in it): the commit, or the branch, checked out. A glob refspec (`*`) onto branches stays a (pattern,
    pattern) pair for _push_hits to match; a short cluster's -o takes the rest of it, or the next token, as its value."""
    positional, longs, shorts, skip, ended = [], set(), "", False, False
    for a in args:
        if skip:
            skip = False
        elif ended or a == "-" or not a.startswith("-"):
            positional.append(a)
        elif a == "--":
            ended = True
        elif a in PUSH_VALUE_OPTS:
            skip = True
        elif a.startswith("--"):
            longs.add(a.split("=", 1)[0])
        else:
            flags, _, value = a[1:].partition("o")
            shorts += flags
            skip = "o" in a[1:] and not value
    if longs & {"--delete", "--dry-run"} or "d" in shorts or "n" in shorts:
        return []
    if longs & {"--all", "--branches", "--mirror"}:
        return ALL_BRANCHES
    refspecs = positional[1:]
    if not refspecs:
        if "--tags" in longs:
            return []
        current = _branch_at(location)
        return [(current, "HEAD")] if current else []
    out = []
    for spec in refspecs:
        src, _, dst = re.sub(r"\$\{[^}]*\}", "$", spec).lstrip("+").partition(":")
        dst = dst or src
        if not src:  # `:<branch>` deletes it
            continue
        if "*" in spec:  # a pattern onto branches (tags and other refs are not branches)
            if not (dst.startswith("refs/") and not dst.startswith("refs/heads/")):
                out.append((dst, src))
            continue
        if dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        elif dst.startswith("refs/"):
            continue
        if dst in ("HEAD", "@") or "$" in dst:
            dst = _branch_at(location) or "HEAD"
        out.append((dst, "HEAD" if src == "@" or "$" in src else src))
    return out


def _judge(held, entry: dict, what: str, tip, refusals, verb: str, early: bool, onto: bool = False):
    """The verdict on `what` (a push or a draft of commit `tip`) for wf_record's `refusals`: None when it may go, advice in
    a plain checkout, else the refusal, its one line saying what lets it go. `early`: the same command commits or moves a
    branch first. `onto`: it goes to the base branch, which is the merge."""
    pid = held.pid
    if onto and entry["place"] != "plain":
        return _refuse(f"{what} puts {pid}'s work on its base branch: that is the merge, and {pid}'s review has not passed; "
                       f"on the operator's accept close {pid} lands it. {OUTSIDE}", WORD)
    if early and entry["place"] != "plain":
        return _refuse(f"{what} may send {pid}'s work, whose review has not passed, and its commit cannot be read before this "
                       f"command runs: make the commit or the branch first, then {verb} in a call of its own. {OUTSIDE}", WORD)
    if not refusals:
        return None
    if entry["place"] == "plain":
        return "advice", (f"sikstack guard: {what} carries {pid}'s work on a branch {pid} has not recorded, so nothing holds it. A "
                          f"PR sent before {pid}'s last review waits for a review of its own and the operator's accept: record "
                          f"the branch first (sikstack pr branch {pid} --name <branch>)")
    more = f" (+{len(refusals) - 1} more)" if len(refusals) > 1 else ""
    first = " ".join(str(refusals[0]).split())
    return _refuse(f"{what} sends {pid}'s work, whose review has not passed, and nothing lets its tip {tip[:7]} go "
                   f"({RECORD_REL}: {first}{more}). The last review lets it go once its record holds at the tip; before that, "
                   f"run a review slice on it (do-whole-phase's reference/review.md, A PR before the last review) and finish it "
                   f"with the operator's accept of that tip, then {verb}. {OUTSIDE}", WORD)


def _changed(call, git) -> list:
    """[the folder] of a call that makes a commit or moves a branch (CHANGES), else []. None: a folder not known, or not on
    disk yet; the engine's own acts on a repo it finds, so its folder is not known either. A `git reset` with no word, or
    whose last word is a file there, moves nothing: git refuses a name that is both a file and a commit."""
    engine, (verb, at) = _engine_args(call.tokens), _gh_verb(call.tokens)
    words = ["git", git[0] or "", *git[1]] if git else ["gh", "pr", *call.tokens[at:]] if verb else ["sikstack", *(engine or [])]
    if git and git[0] == "reset" and git[2] and os.path.lexists(os.path.join(git[2], *git[1][-1:])):
        return []
    where = git[3][0] if git else None if engine else call.cwd
    return [where if where and os.path.isdir(where) else None] if CHANGES.match(" ".join(words)) else []


def _bases(held, e: dict) -> list:
    """The branches a push of `e`'s work onto is its merge: its recorded base and the repo's default branch, but for a branch
    of the phase itself (a stack's lower one)."""
    import wf_record_git  # noqa: E402 - _read_refusals put scripts/ on the path
    configured = next((r.get("default_branch") for r in _registry(held.ws) if e.get("repo") and r.get("name") == e["repo"]), None)
    ours = [o.get("branch") for o in held.entries if o.get("repo") == e.get("repo")]
    found = (re.sub(r"^origin/", "", str(e.get("base"))), wf_record_git.repo_default_branch(e["at"], configured))
    return [b for b in found if b not in ours]


def _push_hits(e: dict, targets, current, here: bool) -> list:
    """[(what is pushed, source, named)] of this push's targets that carry entry `e`'s work: its branch as source or
    destination (`named`; ALL_BRANCHES: it; a glob counts when either side matches it) and, pushed from `here` (the
    phase's own checkout), any other, whose commit then decides (_read_refusals)."""
    name, out = e.get("branch"), []
    ref = f"refs/heads/{name}"
    for branch, src in [(name, ref)] if targets is ALL_BRANCHES else targets:
        if not branch:
            continue
        if "*" in branch + src:
            if name and any(fnmatch.fnmatchcase(n, p) for p in (branch, src) if "*" in p for n in (name, ref)):
                out.append((name, ref, True))
        elif name and (branch == name or src in (name, ref) or src == "HEAD" and current == name):
            out.append((branch, src, True))
        elif here:
            out.append((branch, src, False))
    return out


def _hold_push(args: list, location, session, moved: bool, changed: list):
    known, location = location is not None, session if location is None else location
    if not os.path.isdir(location):
        return None
    ws = _workspace(location) or _workspace(session)
    ended = _ended(ws) if known else []
    if ended:
        verdict = _ended_hold().ended_push(ended, args, location, moved, changed)
        if verdict is not None:
            return verdict
    targets = _push_targets(args, location)
    phases = _held_phases(ws) if targets else []
    if not phases:
        return None
    changed = any(_same_repo(at, location) for at in changed)
    top, current, seen, advice = _toplevel(location), _branch_at(location), {}, None
    for held in phases:
        for e in held.entries:
            unread = not known and not _same_repo(e["at"], location)  # it may be this checkout: a branch the call names tells
            here = bool(e["place"]) and e["at"] == top
            own = here or unread or current is not None and current == e.get("branch")  # its checkout, or its branch in a plain one
            hits = _push_hits(e, _push_targets(args, os.devnull), None, False) if unread else \
                _push_hits(e, targets, current, here or own and changed)
            for branch, src, named in hits if hits and (unread or _same_repo(e["at"], location)) else []:
                tip = _git_out(["rev-parse", "--verify", "-q", f"{src}^{{commit}}"], e["at"] if unread else location)
                key = (held.pid, e["at"], tip, named)
                if tip and key not in seen:
                    seen[key] = _read_refusals(held, e["at"], tip, named)
                refusals = seen.get(key)
                onto = own and refusals is not None and branch in _bases(held, e)
                verdict = _judge(held, e, f"git push of {src} to {branch}" if onto else f"git push of {branch}", tip, refusals,
                                 "push it", own and changed and (known or named), onto)
                if verdict is not None and verdict[0] == "deny":
                    return verdict
                advice = advice or verdict
    return advice


def _flag_at(tokens: list, i: int) -> bool:
    """True when tokens[i] is read as an option of its own, without a table of which options take a value: it comes
    before any `--` and not right after an option token with no `=` (that option may take it as its value: git's
    `-o -h`, gh's `--subject --disable-auto`)."""
    if "--" in tokens[1:i]:
        return False
    prev = tokens[i - 1] if i > 0 else ""
    return not (prev.startswith("-") and prev != "-" and "=" not in prev)


def _asks_help(tokens: list) -> bool:
    """A `-h`/`--help` that the command reads as its help flag (see _flag_at), so it runs nothing."""
    return any(a in ("-h", "--help") and _flag_at(tokens, i) for i, a in enumerate(tokens) if i > 0)


def _gh_verb(tokens: list):
    """(verb, its index) of a `gh pr <verb>` call (`gh -R <repo> pr` too): the first non-option after `pr`, past
    -R/--repo's value; (None, None) for any other."""
    i = tokens.index("pr") + 1 if _base(tokens[0]) == "gh" and "pr" in tokens[1:4] else len(tokens)
    while i < len(tokens):
        a = tokens[i]
        if a in ("-R", "--repo"):
            i += 2
        elif a.startswith("-") and a != "-":
            i += 1
        else:
            return a, i
    return None, None


def _gh_gives(tokens: list, verb_at: int, *names) -> bool:
    """True when the call gives the flag under one of its `names` (`--undo`, `--disable-auto`, `--draft` or `-d`) as a
    flag (_flag_at), bare or `=true`, and nowhere with another value (pflag reads `--undo=false` as not undo, and the
    last one wins: `--draft -d=false` is no draft)."""
    seen = False
    for i in range(verb_at + 1, len(tokens)):
        name, eq, value = tokens[i].partition("=")
        if name not in names:
            continue
        if eq and value != "true":
            return False
        seen = seen or _flag_at(tokens, i)
    return seen


def _gh_heads(tokens: list, verb_at: int):
    """Every reading of `gh pr create`'s head (-H/--head as the next token, `--head=`, attached, or inside a short
    cluster), and whether one of them is certain (`-H <b>`, `--head <b>`, `--head=<b>`, `-H<b>`)."""
    rest, heads, certain = tokens[verb_at + 1:], [], False
    for j, a in enumerate(rest):
        nxt = rest[j + 1] if j + 1 < len(rest) else None
        if a == "--":
            break
        if a in ("-H", "--head") and nxt is not None:
            heads.append(nxt)
            certain = True
        elif a.startswith("--head="):
            heads.append(a[len("--head="):])
            certain = True
        elif a.startswith("-H") and len(a) > 2:
            heads.append(a[2:])
            certain = True
        elif not a.startswith("--") and a.startswith("-") and "H" in a:
            value = a.split("H", 1)[1]
            if value or nxt is not None:
                heads.append(value or nxt)
    return heads, certain


# gh pr ready's and merge's flags that take no value: the word after an option in neither list may be its value
GH_BOOL = ("--admin", "--auto", "--delete-branch", "-d", "--disable-auto", "--merge", "-m", "--rebase", "-r", "--squash",
           "-s", "--undo")
# Those that take the next word as their value, the short ones at the end of a cluster too
GH_TAKES = re.compile(r"-[defmrsw]*[AbFRt]|--(?:author-email|body|body-file|match-head-commit|repo|subject)")
REPO_FLAG = re.compile(r"\0(?:-[defmrsw]*R[=\0]?|--repo[=\0])([^\0]*)")  # and its value, in the words joined by NUL
PULL_URL = re.compile(r"\S*?([^/\s=]+/[^/\s]+)/pull/0*(\d+)(?:\D\S*)?")


def _repo_names(text) -> set:
    """The owner/name of each repo URL or -R value in `text`."""
    return set(re.findall(r"(?:^|[\s/:])([^\s/:]+/[^\s/:]+?)(?:\.git)?/?(?=\s|$)", (text or "").lower()))


def _gh_words(call, verb_at: int) -> tuple:
    """(the words after the verb, the repos -R or else GH_REPO names) of a `gh pr` call: one the guard cannot read is None,
    an option's value ""."""
    takes = [bool(GH_TAKES.fullmatch(t)) for t in call.tokens]
    words = ["" if takes[i - 1] and not takes[i - 2] else _known(t, call.env) for i, t in enumerate(call.tokens)][verb_at + 1:]
    said = [_known(r, call.env) for r in REPO_FLAG.findall("\0".join(call.tokens)) if r]
    default = call.given.get("GH_REPO", os.environ.get("GH_REPO"))
    return words, said or ([None if "$" in default else default] if default else [])


def _elsewhere(entry: dict, said: list, location, opens: bool = False) -> bool:
    """True when a `gh pr` call is about another repo than `entry`'s: the one -R names (`said`; the recorded PR's URL says
    which is `entry`'s) or, with none and for a call that `opens` a PR (its branch is read there), the one checked out at
    `location` (None, a folder not read: never), when it is no worktree or clone of `entry`'s (their remotes tell)."""
    pull = PULL_URL.fullmatch(str(entry.get("url")).lower())
    held, named = {pull.group(1)} if pull else set(), _repo_names("\n".join(r or "" for r in said))
    if said and not opens:
        return bool(held and named) and None not in said and not held & named
    if not location or not _toplevel(location) or _same_repo(entry["at"], location):
        return False
    ours, theirs = (_repo_names(_git_out(["config", "--get-regexp", r"^remote\..*\.(url|pushurl|gh-resolved)$"], p))
                    for p in (entry["at"], location))
    return None not in said and not (held | ours) & (named | theirs)


def _names_pr(word: str, entry: dict, elsewhere: bool) -> bool:
    """True when a word of the call is a URL of the recorded PR or, unless the call is about another repo, its branch
    (`<owner>:<branch>` too) or its number."""
    held, said = (PULL_URL.fullmatch(str(url).lower()) for url in (entry.get("url"), word))
    if said:
        return held is not None and said.groups() == held.groups()
    return not elsewhere and (word.split(":", 1)[-1] == entry["branch"]
                              or held is not None and word.lstrip("#").lstrip("0") == held.group(2))


def _may_be_held(call, verb_at: int, entry: dict, location, moved: bool) -> bool:
    """True when a `gh pr ready` / `merge` call names the recorded PR with any of its words; or names no PR for certain and
    could mean this one: a word unread here, more words from xargs, or gh's default, the branch checked out (one the
    same command switches to, or a folder not on disk yet, is unknown)."""
    words, said = _gh_words(call, verb_at)
    elsewhere = _elsewhere(entry, said, location)
    if any(w and _names_pr(w, entry, elsewhere) for w in words):
        return True
    for before, word in zip(["", *words], words):  # a readable operand: not an option, nor maybe an option's value
        if word and not word.startswith("-") and before is not None and (
                not before.startswith("-") or "=" in before or before in GH_BOOL):
            return False
    return call.xargs or None in words or not elsewhere and (moved or location is None or _branch_at(location) == entry["branch"])


def _hold_gh(call, session, moved: bool, changed: list):
    """`gh pr ready` / `gh pr merge` of a held PR (_may_be_held), but for `--undo` / `--disable-auto` given as flags, bare or
    `=true`. `gh pr create` (or its alias `new`) of a held branch (its -H/--head, else the current branch) that is no
    draft, whatever a review says, or whose tip wf_record does not let go; one of the phase's own checkout counts whatever
    its branch, and a head the guard cannot read is the branch checked out. `moved`: the same command switched branches
    before it; `changed`: the folders of its calls that commit or move a branch (_changed)."""
    tokens, location = call.tokens, call.cwd
    verb, verb_at = _gh_verb(tokens)
    opens = verb in ("create", "new")
    if not opens and verb not in ("ready", "merge"):
        return None
    location = session if location is None and opens else location
    if not opens and _gh_gives(tokens, verb_at, "--undo" if verb == "ready" else "--disable-auto"):
        return None
    inside = location is not None and os.path.isdir(location)
    ws = (_workspace(location) if inside else None) or _workspace(session)
    ended = _ended(ws)
    if ended:
        verdict = _ended_hold().ended_gh(ended, call, verb, verb_at, call.cwd if inside else None, moved)
        if verdict is not None:
            return verdict
    phases = _held_phases(ws)
    if not opens:
        for held in phases:
            pid = held.pid
            for e in held.entries:
                if e["place"] is None and _may_be_held(call, verb_at, e, location if inside else None, moved):
                    pr = e.get("url") or "not recorded yet: sikstack pr record"
                    return _refuse(f"gh pr {verb} here is, or may be, {pid}'s PR ({pr}, branch {e['branch']}), and {pid}'s "
                                   f"review has not passed: run the review; on the operator's accept close {pid} makes it "
                                   f"Ready and lands it. For another PR, name it by its URL, written out. {OUTSIDE}", WORD)
        return None
    if not phases:
        return None
    top = _toplevel(location) if inside else None
    heads, certain = _gh_heads(tokens, verb_at)
    said = _gh_words(call, verb_at)[1]
    heads = [_known(h, call.env) for h in heads]
    out = _branch_at(location) if inside else None
    current = None if certain and None not in heads else out
    names = [h.split(":", 1)[-1] for h in heads if h is not None]
    changed = inside and any(_same_repo(at, location) for at in changed)
    draft, advice = _gh_gives(tokens, verb_at, "--draft", "-d"), None
    for held in phases:
        for e in held.entries:
            branch, at = e.get("branch"), e["at"]
            named = bool(branch) and (branch in names or branch == current and _same_repo(at, location))
            if not named and not (e["place"] and current is not None and at == top) or _elsewhere(e, said, call.cwd, True):
                continue
            branch = branch if named else current
            repo_at = at if at is not None and os.path.isdir(at) else (location if inside else None)
            tip = repo_at and (_git_out(["rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}"], repo_at)
                               or _git_out(["rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}^{{commit}}"], repo_at))
            refusals = _read_refusals(held, at, tip, named) if tip and (draft or e["place"]) else None
            if not draft and (e["place"] is None or e["place"] == "set" and refusals is not None):
                base = re.sub(r"^origin/", "", str(e.get("base")))
                return _refuse(f"{branch} is {held.pid}'s PR branch and {held.pid}'s review has not passed: until then its PR "
                               f"opens only as a draft, that flag first (gh pr create --draft --base {base} --head {branch} ...); "
                               f"close {held.pid} makes it Ready on the operator's accept. {OUTSIDE}", WORD)
            verdict = _judge(held, e, f"gh pr {verb} of {branch}", tip, refusals, "open it",
                             changed and (branch == out or bool(e["place"]) and at == top))
            if verdict is not None and verdict[0] == "deny":
                return verdict
            advice = advice or verdict
    return advice


def decide_hold(command: str, cwd):
    """The refusal of a command that pushes or opens a held phase's work before wf_record lets its tip go, opens its PR as
    more than a draft, or makes that PR Ready or merges it before the pass (every session); else the first line of advice,
    or None. Never raises: any failure passes."""
    moved, changed, advice = False, [], None
    try:
        for call in _calls(command, cwd, {"HOME": os.path.expanduser("~"), **os.environ}):
            if _asks_help(call.tokens):
                continue
            git = _git_parts(call)
            args = [_known(a, call.env) or a for a in git[1]] if git and git[0] == "push" else None
            # with no folder given, only a full path passes here: never a remote's name, nor (`://`) a URL
            if args and "://" not in " ".join(args) and _temp_remote(args, None, call, os.path.realpath(cwd), False):
                continue
            verdict = _hold_gh(call, cwd, moved, changed) if args is None else _hold_push(args, git[3][0], cwd, moved, changed)
            if verdict is not None and verdict[0] == "deny":
                return verdict
            advice = advice or verdict
            moved = moved or _base(call.tokens[0]) in ("git", "gh") and bool({"switch", "checkout"} & set(call.tokens))
            changed += _changed(call, git)
    except Exception:  # noqa: BLE001 - the hold fails open
        return None
    return advice
