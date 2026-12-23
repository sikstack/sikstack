"""The guard's pass-record hold (P125), below guard.py: a held phase's PR branch is not pushed or opened before
scripts/wf_record.py finds its read, it opens only as a draft before the pass, and its PR is not made Ready or merged
before the pass (which waits for the operator's word). A phase is held while `phase new` stamped it `pass_record`, it has
a recorded PR branch and its review has not passed. The workspace is the nearest `.sikstack/` above the folder the call
runs in, else the session's. It fails open: an unreadable workspace, a missing module, a legacy phase (no stamp), a
branch no phase recorded and, for a push or a draft, a phase with no product file pass. Its limit: a held PR that `pr
record` has not recorded is known by its branch alone, so a Ready or merge naming it by URL or number passes."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys

from guard_shell import _base, _calls, _git_parts, _known, _refuse, WORD


# ------------------------------------------------------------------------------------- the pass-record hold (P125)

RECORD_REL = "topics/review-record.json"  # scripts/wf_record.py's RECORD_REL, named before the import
# git push's options that take their value as the next token (`git push -h`); of its short options only -o takes one
PUSH_VALUE_OPTS = ("--push-option", "--receive-pack", "--exec", "--repo", "--recurse-submodules")
ALL_BRANCHES = object()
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
    """The nearest `.sikstack/` (with works/phases/active/) at or above `start`, or None."""
    p = os.path.realpath(start)
    while True:
        cand = os.path.join(p, ".sikstack")
        if os.path.isdir(os.path.join(cand, "works", "phases", "active")):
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


def _held_phases(ws: str) -> list:
    """[(id, folder, phase.json, recorded PR branches)] of every active phase `phase new` stamped pass_record whose review
    has not passed; a phase.json that cannot be read is skipped (fail open)."""
    active = os.path.join(ws, "works", "phases", "active")
    out = []
    for name in sorted(os.listdir(active)):
        data = _read_json(os.path.join(active, name, "phase.json"))
        if data is None or not data.get("pass_record"):
            continue
        review = data.get("review")
        if isinstance(review, dict) and review.get("status") == "pass":
            continue
        pr = data.get("pr")
        entries = [e for e in (pr.get("branches") or []) if isinstance(e, dict) and isinstance(e.get("branch"), str)] \
            if isinstance(pr, dict) and isinstance(pr.get("branches"), list) else []
        if entries:
            out.append((data.get("id") if isinstance(data.get("id"), str) else name, os.path.join(active, name), data, entries))
    return out


def _entry_path(entry: dict, host: str, repos: dict):
    """Where a recorded branch's repo lives (the host on a single-repo install), or None when the registry names none."""
    repo = entry.get("repo")
    if repo is None:
        return host
    return repos[repo][1] if repo in repos else None


def _same(path, top) -> bool:
    return path is None or top is None or os.path.realpath(path) == top


def _read_refusals(ws: str, pid: str, pdir: str, data: dict, top, tip: str):
    """wf_record's R0 (any kind) and R1 for the phase with the pushed repo (`top`) at `tip`, the others at their HEAD:
    the ranges `phase scope` reads (base = the engine's base rule, wf_record_git.resolve_base, from the phase's anchor;
    files = the product files base..head). None when the record does not apply (no product file)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import wf_record  # noqa: E402 - the S1 validator; a missing module fails open (the caller's except)
    import wf_record_git  # noqa: E402
    from pathlib import Path
    host, repos = _host_and_repos(ws)
    ws_rel = os.path.relpath(os.path.realpath(ws), host)
    spaces = [("host", host, data.get("host_anchors"), "",
               [".", f":(exclude){ws_rel}"] + [f":(exclude){rel}" for rel, _ in repos.values()])]
    anchors = data.get("repo_anchors") if isinstance(data.get("repo_anchors"), dict) else {}
    spaces += [(name, path, anchors.get(name), rel + "/", ["."]) for name, (rel, path) in repos.items()]
    defaults = {r.get("name"): r.get("default_branch") for r in _registry(ws)}
    entries = []
    for name, cwd, anchor, prefix, spec in spaces:
        if not isinstance(anchor, dict) or "created" not in anchor or not os.path.isdir(cwd) or _toplevel(cwd) != os.path.realpath(cwd):
            continue
        head = tip if os.path.realpath(cwd) == top else _git_out(["rev-parse", "--verify", "-q", "HEAD^{commit}"], cwd)
        base = wf_record_git.resolve_base(cwd, anchor.get("created"), defaults.get(name) if name != "host" else None, head=head)["base"] \
            if head else None
        listed = _git_out(["diff", "--name-only", "--relative", "--no-color", base, head, "--", *spec], cwd) if base else None
        files = [f for f in (listed or "").splitlines() if f.strip()]
        if files:
            entries.append({"name": name, "cwd": cwd, "base": base, "head": head, "files": files, "prefix": prefix})
    if not entries:
        return None
    rec, bad = wf_record.load(Path(pdir) / wf_record.RECORD_REL)
    if bad:
        return [f"R0: {wf_record.RECORD_REL} {bad}"]
    acceptance = data.get("acceptance")
    return wf_record.check(rec, phase=pid, pdir=Path(pdir), ranges=wf_record_git.scope_ranges(entries),
                           slices=wf_record.phase_slices(Path(pdir)), any_kind=True,
                           required_gate=isinstance(acceptance, dict) and acceptance.get("required") is True)


def _push_targets(args: list, location):
    """[(branch, source)] a `git push` with these arguments updates (ALL_BRANCHES for --all/--branches/--mirror; [] for a
    delete, a dry run or tags alone). No refspec: the current branch. `@` is HEAD; a glob refspec (`*`) onto branches
    stays a (pattern, pattern) pair for _hold_push to match; a short cluster's -o takes the rest of it, or the next
    token, as its value."""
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
        src, _, dst = spec.lstrip("+").partition(":")
        dst = dst or src
        if not src:  # `:<branch>` deletes it
            continue
        if "*" in spec:  # a pattern onto branches (tags and other refs are not branches)
            if not (dst.startswith("refs/") and not dst.startswith("refs/heads/")):
                out.append((dst, src))
            continue
        src = "HEAD" if src == "@" else src
        if dst in ("HEAD", "@"):
            dst = _branch_at(location) or ""
        if dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        elif dst.startswith("refs/"):
            continue
        if dst:
            out.append((dst, src))
    return out


def _hold_reason(pid: str, label: str, tip: str, refusals: list, verb: str) -> tuple:
    more = f" (+{len(refusals) - 1} more)" if len(refusals) > 1 else ""
    first = " ".join(str(refusals[0]).split())
    return _refuse(f"{label} is {pid}'s recorded PR branch and {pid}'s review has not passed: no fresh-eyes read covers its "
                   f"tip {tip[:7]} ({RECORD_REL}: {first}{more}). Run read-code on the branch, fix what it upholds and rule "
                   f"every finding (kind: read, heads at the tip), or let the review write its record (kind: review), then "
                   f"{verb}. {OUTSIDE}", WORD)


def _push_hits(e: dict, targets) -> list:
    """[(branch, source)] of this push's targets that update the recorded branch `e` (ALL_BRANCHES: it; a glob holds
    when either side matches it)."""
    pairs = [(e["branch"], f"refs/heads/{e['branch']}")] if targets is ALL_BRANCHES else targets
    out = []
    for branch, src in pairs:
        if "*" in branch or "*" in src:
            names = (e["branch"], f"refs/heads/{e['branch']}")
            if not any(fnmatch.fnmatchcase(n, p) for p in (branch, src) if "*" in p for n in names):
                continue
            branch, src = e["branch"], f"refs/heads/{e['branch']}"
        if branch == e["branch"]:
            out.append((branch, src))
    return out


def _hold_push(args: list, location):
    if location is None or not os.path.isdir(location):
        return None
    ws = _workspace(location)
    held = _held_phases(ws) if ws else []
    if not held:
        return None
    host, repos = _host_and_repos(ws)
    top = _toplevel(location)
    targets = _push_targets(args, location)
    for pid, pdir, data, entries in held:
        for e in entries:
            if not _same(_entry_path(e, host, repos), top):
                continue
            for branch, src in _push_hits(e, targets):
                tip = _git_out(["rev-parse", "--verify", "-q", f"{src}^{{commit}}"], location)
                refusals = _read_refusals(ws, pid, pdir, data, top, tip) if tip else None
                if refusals:
                    return _hold_reason(pid, f"git push of {branch}", tip, refusals, "push it")
    return None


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


# gh pr ready's and merge's flags that take no value: the word after any other option may be that option's value
GH_BOOL = ("--admin", "--auto", "--delete-branch", "-d", "--disable-auto", "--merge", "-m", "--rebase", "-r", "--squash",
           "-s", "--undo")
PULL_URL = re.compile(r"\S*?([^/\s=]+/[^/\s]+)/pull/0*(\d+)(?:\D\S*)?")


def _names_pr(word: str, entry: dict) -> bool:
    """True when a word of the call is the recorded PR's branch (`<owner>:<branch>` too), its number, or a URL of it."""
    if word.split(":", 1)[-1] == entry["branch"]:
        return True
    held = PULL_URL.fullmatch(entry["url"].lower()) if isinstance(entry.get("url"), str) else None
    said = PULL_URL.fullmatch(word.lower())
    if held is None:
        return False
    return said.groups() == held.groups() if said else word.lstrip("#").lstrip("0") == held.group(2)


def _may_be_held(call, verb_at: int, entry: dict, location, moved: bool) -> bool:
    """True when a `gh pr ready` / `merge` call names the recorded PR with any of its words; or names no PR for certain and
    could mean this one: a word unread here, more words from xargs, or gh's default, the branch checked out (one the
    same command switches to, or a folder not on disk yet, is unknown)."""
    words = [_known(t, call.env) for t in call.tokens[verb_at + 1:]]
    if any(w is not None and _names_pr(w, entry) for w in words):
        return True
    for before, word in zip(["", *words], words):  # a readable operand: not an option, nor maybe an option's value
        if word and not word.startswith("-") and before is not None and (
                not before.startswith("-") or "=" in before or before in GH_BOOL):
            return False
    return call.xargs or None in words or moved or location is None or _branch_at(location) == entry["branch"]


def _hold_gh(call, session, moved: bool):
    """`gh pr ready` / `gh pr merge` of a held PR (_may_be_held), but for `--undo` / `--disable-auto` given as flags, bare or
    `=true`. `gh pr create` (or its alias `new`) of a held branch (its -H/--head, else the current branch) that is no
    draft, whatever a read says, or with no read of its tip. `moved`: the same command switched branches before it."""
    tokens, location = call.tokens, call.cwd
    verb, verb_at = _gh_verb(tokens)
    opens = verb in ("create", "new")
    if not opens and verb not in ("ready", "merge"):
        return None
    if not opens and _gh_gives(tokens, verb_at, "--undo" if verb == "ready" else "--disable-auto"):
        return None
    inside = location is not None and os.path.isdir(location)
    ws = (_workspace(location) if inside else None) or _workspace(session)
    held = _held_phases(ws) if ws else []
    if not opens:
        for pid, _pdir, _data, entries in held:
            for e in entries:
                if _may_be_held(call, verb_at, e, location if inside else None, moved):
                    pr = e.get("url") or "not recorded yet: sikstack pr record"
                    return _refuse(f"gh pr {verb} here is, or may be, {pid}'s PR ({pr}, branch {e['branch']}), and {pid}'s "
                                   f"review has not passed: run the review; on the operator's accept close {pid} makes it "
                                   f"Ready and lands it. For another PR, name it by its URL, written out. {OUTSIDE}", WORD)
        return None
    if not held:
        return None
    host, repos = _host_and_repos(ws)
    top = _toplevel(location) if inside else None
    heads, certain = _gh_heads(tokens, verb_at)
    current = None if certain or not inside else _branch_at(location)
    named = [h.split(":", 1)[-1] for h in heads]
    draft = _gh_gives(tokens, verb_at, "--draft", "-d")
    for pid, pdir, data, entries in held:
        for e in entries:
            branch, at = e["branch"], _entry_path(e, host, repos)
            if not (branch in named or (branch == current and _same(at, top))):
                continue
            if not draft:
                return _refuse(f"{branch} is {pid}'s recorded PR branch and {pid}'s review has not passed: until then its PR "
                               f"opens only as a draft, that flag first (gh pr create --draft --base {e.get('base')} --head "
                               f"{branch} ...); close {pid} makes it Ready on the operator's accept. {OUTSIDE}", WORD)
            repo_at = at if at is not None and os.path.isdir(at) else (location if inside else None)
            if repo_at is None:
                continue
            tip = (_git_out(["rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}"], repo_at)
                   or _git_out(["rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}^{{commit}}"], repo_at))
            refusals = _read_refusals(ws, pid, pdir, data, _toplevel(repo_at), tip) if tip else None
            if refusals:
                return _hold_reason(pid, f"gh pr {verb} of {branch}", tip, refusals, "open it")
    return None


def decide_hold(command: str, cwd):
    """The refusal of a command that pushes or opens a held phase's PR branch with no read of its tip, opens it as more than a
    draft, or makes that PR Ready or merges it before the pass (every session); else None. Never raises: any failure
    passes."""
    moved = False
    try:
        for call in _calls(command, cwd, {"HOME": os.path.expanduser("~"), **os.environ}):
            if _asks_help(call.tokens):
                continue
            git = _git_parts(call)
            verdict = _hold_push(git[1], git[3][0]) if git and git[0] == "push" else _hold_gh(call, cwd, moved)
            if verdict is not None:
                return verdict
            moved = moved or _base(call.tokens[0]) in ("git", "gh") and bool({"switch", "checkout"} & set(call.tokens))
    except Exception:  # noqa: BLE001 - the hold fails open
        return None
    return None
