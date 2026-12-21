"""The guard's pass-record hold (P125), below guard.py: a held phase's PR branch is not pushed or opened before
scripts/wf_record.py finds its read, and its PR is not made Ready or merged before the pass; and an unopened
branch of a phase whose acceptance gate is required is not pushed or opened before the operator's cleared word,
whatever a read says. It fails open."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys

from guard_shell import _assignments, _base, _bodies_out, _git_call, _git_push_args, _path, _segments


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


def _unopened_phases(ws: str) -> list:
    """[(id, folder, phase.json, unopened PR branches)] of every active phase whose acceptance gate is required and not
    cleared, with its recorded PR branches that have no URL: nothing reaches GitHub before the operator's word,
    so their push and their gh pr create wait for `gate clear`, whatever a read says. A waived gate records no word:
    there the pass-record hold (_held_phases) lifts at the pass. Its own list, never a longer _held_phases, so the
    workspace-wide ready and merge hold keeps its scope. A phase.json that cannot be read is skipped (fail open)."""
    active = os.path.join(ws, "works", "phases", "active")
    out = []
    for name in sorted(os.listdir(active)):
        data = _read_json(os.path.join(active, name, "phase.json"))
        acceptance = data.get("acceptance") if data is not None else None
        if not (isinstance(acceptance, dict) and acceptance.get("required") is True and not acceptance.get("cleared_at")):
            continue
        pr = data.get("pr")
        entries = [e for e in (pr.get("branches") or []) if isinstance(e, dict) and isinstance(e.get("branch"), str)
                   and not e.get("url")] if isinstance(pr, dict) and isinstance(pr.get("branches"), list) else []
        if entries:
            out.append((data.get("id") if isinstance(data.get("id"), str) else name, os.path.join(active, name), data, entries))
    return out


def _preview_line(ws: str, pid: str, e: dict) -> str:
    """The engine's own re-preview line for the branch (wf_pr_preview.preview_line, the one the reread prints). The
    engine's store finds its root at import (and exits when there is none), so SIKSTACK_ROOT names `ws` first and is
    put back after; if the engine cannot be read, the pr skill's step is named instead."""
    saved = os.environ.get("SIKSTACK_ROOT")
    try:
        os.environ["SIKSTACK_ROOT"] = ws
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        from wf_pr_preview import preview_line
        return preview_line(pid, e)
    except BaseException:  # noqa: BLE001 - a SystemExit from the store's import too: the deny still stands
        return "pr skill: Preview the branches"
    finally:
        if saved is None:
            os.environ.pop("SIKSTACK_ROOT", None)
        else:
            os.environ["SIKSTACK_ROOT"] = saved


def _word_reason(ws: str, pid: str, label: str, e: dict) -> tuple:
    return "deny", (f"sikstack guard: {label} is {pid}'s recorded PR branch, not opened yet, and {pid}'s acceptance gate "
                    f"is required and not cleared: nothing reaches GitHub before the operator's word. Preview it "
                    f"({_preview_line(ws, pid, e)}) and show the operator; once they accept (sikstack gate {pid} clear "
                    f"--words \"<their words>\"), close {pid}'s reread says how to push it and open it (pr skill: Open "
                    f"on the word). {OUTSIDE}")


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


def _read_tip(e: dict, tip):
    """The commit a read of this branch's tip covers: a carved branch still at the tip `pr carve` wrote is read as the
    working head it was carved from (the commit the review read); any other tip as itself."""
    carved = e.get("carved_from")
    if isinstance(carved, dict) and tip and carved.get("tip") == tip and isinstance(carved.get("work"), str) \
            and re.fullmatch(r"[0-9a-f]{40}", carved["work"]):
        return carved["work"]
    return tip


def _hold_reason(pid: str, label: str, tip: str, refusals: list, verb: str) -> tuple:
    more = f" (+{len(refusals) - 1} more)" if len(refusals) > 1 else ""
    first = " ".join(str(refusals[0]).split())
    return "deny", (f"sikstack guard: {label} is {pid}'s recorded PR branch and {pid}'s review has not passed: no "
                    f"fresh-eyes read covers its tip {tip[:7]} ({RECORD_REL}: {first}{more}). Run read-code on the "
                    f"branch, fix what it upholds and rule every finding (kind: read, heads at the tip), or let the "
                    f"review write its record (kind: review), then {verb}. {OUTSIDE}")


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
    unopened = _unopened_phases(ws) if ws else []
    held = _held_phases(ws) if ws else []
    if not held and not unopened:
        return None
    host, repos = _host_and_repos(ws)
    top = _toplevel(location)
    targets = _push_targets(args, location)
    for pid, _pdir, _data, entries in unopened:  # before the operator's word, whatever a read says
        for e in entries:
            if _same(_entry_path(e, host, repos), top) and _push_hits(e, targets):
                return _word_reason(ws, pid, f"git push of {e['branch']}", e)
    for pid, pdir, data, entries in held:
        for e in entries:
            if not _same(_entry_path(e, host, repos), top):
                continue
            for branch, src in _push_hits(e, targets):
                tip = _git_out(["rev-parse", "--verify", "-q", f"{src}^{{commit}}"], location)
                refusals = _read_refusals(ws, pid, pdir, data, top, _read_tip(e, tip)) if tip else None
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
    """(verb, its index) of a `gh pr <verb>` call: the first non-option after `pr`, past -R/--repo's value."""
    i = tokens.index("pr") + 1
    while i < len(tokens):
        a = tokens[i]
        if a in ("-R", "--repo"):
            i += 2
        elif a.startswith("-") and a != "-":
            i += 1
        else:
            return a, i
    return None, None


def _gh_undoes(tokens: list, verb_at: int, flag: str) -> bool:
    """True when the call gives `flag` (`--undo`, `--disable-auto`) as a flag (_flag_at), bare or `=true`, and nowhere
    with another value (pflag reads `--undo=false` as not undo; the last one wins)."""
    seen = False
    for i in range(verb_at + 1, len(tokens)):
        name, eq, value = tokens[i].partition("=")
        if name != flag:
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


# gh pr merge's flags that take no value (`gh pr merge -h`): the only words besides the URL a close line may carry
GH_BOOL = ("--admin", "--auto", "--delete-branch", "-d", "--disable-auto", "--merge", "-m", "--rebase", "-r", "--squash",
           "-s")


def _url(u: str) -> str:
    return u[:-1] if u.endswith("/") else u


def _close_line(command: str):
    """(verb, url) when the whole Bash command is exactly a line `close` prints: `gh pr ready <url>`, or `gh pr merge
    <url>` with boolean flags only (GH_BOOL, bare or `=true`); else None. shlex reads it with the shell's operators split
    out (`;`, `|`, `&`, `(`, `)`, `<`, `>`), so an operator, a newline, a quote error or any other word (a value, `-R`,
    `--`, `cd`, an assignment, a `$(...)`) makes it no close line, and the hold judges it as any other call."""
    if "\n" in command.strip() or "\r" in command:
        return None
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split, lex.commenters = True, ""
        tokens = list(lex)
    except ValueError:
        return None
    if len(tokens) < 4 or tokens[:2] != ["gh", "pr"] or tokens[2] not in ("ready", "merge"):
        return None
    urls = [t for t in tokens[3:] if not t.startswith("-")]
    flags = [t.partition("=") for t in tokens[3:] if t.startswith("-")]
    if len(urls) != 1 or (tokens[2] == "ready" and flags):
        return None
    if any(name not in GH_BOOL or (eq and value != "true") for name, eq, value in flags):
        return None
    return tokens[2], urls[0]


def _closable(ws: str, held: list) -> set:
    """The recorded PR URLs (trailing slash dropped) of the workspace's active phases that passed or are not stamped,
    minus every held phase's: what `close` names in its ready and land steps."""
    active = os.path.join(ws, "works", "phases", "active")
    out = set()
    for name in os.listdir(active):
        data = _read_json(os.path.join(active, name, "phase.json"))
        if data is None:
            continue
        review = data.get("review")
        if data.get("pass_record") and not (isinstance(review, dict) and review.get("status") == "pass"):
            continue
        pr = data.get("pr")
        branches = pr.get("branches") if isinstance(pr, dict) else None
        out |= {_url(e["url"]) for e in (branches if isinstance(branches, list) else [])
                if isinstance(e, dict) and isinstance(e.get("url"), str) and e["url"]}
    return out - {_url(e["url"]) for *_, entries in held for e in entries if isinstance(e.get("url"), str)}


OPERATOR_WORDS = {"|": "a pipe (`|`)", "||": "a `||` chain", "&&": "a `&&` chain", ";": "a `;` chain", "&": "a `&`",
                  "(": "a subshell", ")": "a subshell", "<": "a redirect", ">": "a redirect"}


def _not_bare(command: str, verb: str) -> str:
    """What keeps a `gh pr <verb> <url>` command from being a close line (_close_line), in a few words: the first
    shell operator, newline or quote error, else a word before `gh`, else an option a close line does not take."""
    if "\n" in command.strip() or "\r" in command:
        return "a newline"
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split, lex.commenters = True, ""
        tokens = list(lex)
    except ValueError:
        return "a quote error"
    for t in tokens:
        if t and all(c in "();<>|&" for c in t):
            return OPERATOR_WORDS.get(t, OPERATOR_WORDS.get(t[0], f"`{t}`"))
    if tokens[:2] != ["gh", "pr"]:
        return f"`{tokens[0]}` before `gh pr {verb}`" if tokens else "no command"
    for t in tokens[3:]:
        name, eq, value = t.partition("=")
        if t.startswith("-") and (verb == "ready" or name not in GH_BOOL or (eq and value != "true")):
            return f"the option `{t}`"
    return "a word besides its URL"


def _own_url(tokens: list, verb_at: int, closable: set):
    """The passed phase's PR URL (in `closable`) a `gh pr ready` / `merge` call names as its PR, or None: an operand,
    never the value of an option that takes one (`--subject <text>`)."""
    value = False
    for t in tokens[verb_at + 1:]:
        if value:
            value = False
        elif t.startswith("-"):
            value = "=" not in t and t not in GH_BOOL + ("--", "--undo")
        elif _url(t) in closable:
            return _url(t)
    return None


def _ready_reason(verb: str, held: list, own=None, command: str = "") -> tuple:
    """The deny of a `gh pr ready` / `merge` while a phase is held. A command naming a passed phase's own PR URL (`own`)
    that is no close line leads with that cause: only the bare command passes for that PR."""
    prs = "; ".join(f"{pid}'s {e['url'] if isinstance(e.get('url'), str) and e['url'] else 'branch'} ({e['branch']})"
                    for pid, _pdir, _data, entries in held for e in entries)
    closes = ", ".join(f"close {pid}" for pid, *_ in held)
    if own is not None:
        flag = " with its method flag" if verb == "merge" else ""
        return "deny", (f"sikstack guard: only the bare command passes for {own}, a passed phase's PR: run exactly "
                        f"`gh pr {verb} {own}`{flag} as the whole command; this one has {_not_bare(command, verb)}. "
                        f"Every other gh pr ready and merge waits for the pass of {prs}. {OUTSIDE}")
    return "deny", (f"sikstack guard: gh pr {verb} waits while a phase's review has not passed: {prs} waits for its "
                    f"pass, and every gh pr ready and merge in this workspace waits with it, whatever PR it names -- "
                    f"run the review, then {closes} lands it (a draft is made Ready there). A passed phase's own close "
                    f"line still passes: exactly `gh pr ready <url>` or `gh pr merge <url>` with its method flag, as the "
                    f"whole command (no redirect, pipe, cd, -R or other option). For an unrelated PR: {OUTSIDE}")


def _hold_gh(tokens: list, location, session=None, close_line=None, command: str = ""):
    """`gh pr ready` / `gh pr merge`: any call while the workspace holds a phase, whatever it selects (only `--undo` /
    `--disable-auto` given as flags, bare or `=true`, pass, and a whole command that is a close line, _close_line, of a
    passed or unstamped phase's recorded PR URL, _closable). `gh pr create` of a held branch (its -H/--head, else the
    current branch) with no read of its tip, and of an unopened branch of a phase whose required gate is not
    cleared, whatever a read says. The workspace is the nearest above the command's folder, else the session's
    (`cd /tmp && ...`)."""
    verb, verb_at = _gh_verb(tokens)
    if verb not in ("create", "ready", "merge"):
        return None
    if verb != "create" and _gh_undoes(tokens, verb_at, "--undo" if verb == "ready" else "--disable-auto"):
        return None
    inside = location is not None and os.path.isdir(location)
    ws = _workspace(location) if inside else None
    if ws is None and session is not None and os.path.isdir(session):
        ws = _workspace(session)
    held = _held_phases(ws) if ws else []
    if verb != "create":
        if not held:
            return None
        closable = _closable(ws, held)
        if close_line is not None and close_line[0] == verb and _url(close_line[1]) in closable:
            return None
        return _ready_reason(verb, held, _own_url(tokens, verb_at, closable), command)
    unopened = _unopened_phases(ws) if ws else []
    if not held and not unopened:
        return None
    host, repos = _host_and_repos(ws)
    top = _toplevel(location) if inside else None
    heads, certain = _gh_heads(tokens, verb_at)
    current = None if certain or not inside else _branch_at(location)
    named = [h.split(":", 1)[-1] for h in heads]
    for pid, _pdir, _data, entries in unopened:  # before the operator's word, whatever a read says
        for e in entries:
            if e["branch"] in named or (e["branch"] == current and _same(_entry_path(e, host, repos), top)):
                return _word_reason(ws, pid, f"gh pr create of {e['branch']}", e)
    for pid, pdir, data, entries in held:
        for e in entries:
            branch, at = e["branch"], _entry_path(e, host, repos)
            if not (branch in named or (branch == current and _same(at, top))):
                continue
            repo_at = at if at is not None and os.path.isdir(at) else (location if inside else None)
            if repo_at is None:
                continue
            tip = (_git_out(["rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}"], repo_at)
                   or _git_out(["rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}^{{commit}}"], repo_at))
            refusals = _read_refusals(ws, pid, pdir, data, _toplevel(repo_at), _read_tip(e, tip)) if tip else None
            if refusals:
                return _hold_reason(pid, f"gh pr create of {branch}", tip, refusals, "open it")
    return None


def decide_hold(command: str, cwd):
    """("deny", reason) when the command pushes or opens a held phase's PR branch with no read of its tip, pushes or opens
    an unopened branch before a required gate's cleared word, or makes a PR Ready or merges it before the pass (every
    session); else None. Never raises: any failure passes."""
    try:
        if not re.search(r"\b(push|gh)\b", command):
            return None
        close_line = _close_line(command)  # the whole command as given, before any part of it is cut out
        whole, command = command, _bodies_out(command)
        names, where, exported = _assignments(command), cwd, {}
        for assigned, tokens in _segments(command, env=True):
            if tokens[0] in ("cd", "pushd"):
                where = _path(tokens[1] if len(tokens) > 1 else "~", where, names)
                continue
            if tokens[0] == "export":
                exported.update(t.split("=", 1) for t in tokens[1:] if "=" in t)
                continue
            if _asks_help(tokens):
                continue
            verdict = None
            push = _git_push_args(tokens)
            if push is not None:
                git = _git_call(tokens, where, {**exported, **assigned}, names)
                verdict = _hold_push(push, git[2][0] if git and git[2] else where)
            elif _base(tokens[0]) == "gh" and "pr" in tokens[1:4]:  # `gh pr ...`, `gh -R <repo> pr ...`
                verdict = _hold_gh(tokens, where, cwd, close_line, whole)
            if verdict is not None:
                return verdict
    except Exception:  # noqa: BLE001 - the hold fails open
        return None
    return None
