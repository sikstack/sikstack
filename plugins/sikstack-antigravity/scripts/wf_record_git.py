"""The pass record's git reads, below wf_record: a diff's added lines and patch-id, the base rule (resolve_base, the
guard hook calls it too), a phase's scope ranges and the product files a finding may name. Stdlib only, but for
R0's own-diff identity (`wf_record_own`, stdlib and wf_release, imported where R0 reads a moved head)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # `git hash-object -t tree /dev/null`
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
HEX_RE = re.compile(r"[0-9a-f]{7,40}")
SHA_HEX_RE = re.compile(r"[0-9a-f]{4,64}")  # a rev handed to git from a record: hex only, so never an option


def _head_matches(recorded, actual) -> bool:
    return isinstance(recorded, str) and isinstance(actual, str) and len(recorded) >= 7 and actual.startswith(recorded)


def added_spans(diff_text: str) -> dict:
    """{path: [(first, last), ...]}: the added line ranges of a `git diff -U0` (head side; a pure deletion adds none)."""
    spans, path = {}, None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            raw = line[4:].strip()
            if raw.startswith('"') and raw.endswith('"'):
                raw = raw[1:-1]
            path = None if raw == "/dev/null" else (raw[2:] if raw.startswith("b/") else raw)
            if path is not None:
                spans.setdefault(path, [])
            continue
        m = HUNK_RE.match(line)
        if m and path is not None:
            start, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            if n:
                spans[path].append((start, start + n - 1))
    return spans


def git_added_spans(cwd, base: str, head: str, paths=None) -> dict:
    """`added_spans` of `git diff -U0 -M --relative <base> <head>` in `cwd` (paths relative to it, as `phase scope` lists
    them; base may be the empty tree), read-only. None when the diff cannot be read (R1 then places nothing on it)."""
    cmd = ["git", "diff", "-U0", "-M", "--relative", "--no-color", "--no-ext-diff", base, head]
    if paths:
        cmd += ["--", *paths]
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return added_spans(proc.stdout) if proc.returncode == 0 else None


def diff_patch_id(cwd, base: str, head: str):
    """`git diff --binary <base> <head> | git patch-id --verbatim` in `cwd` (default context; --verbatim is --stable
    that keeps whitespace, so an indentation change is a change), or None: a rev that is not a hex sha (never passed
    on, so a record cannot inject an option), an empty diff or any git error."""
    if not all(isinstance(x, str) and SHA_HEX_RE.fullmatch(x) for x in (base, head)):
        return None
    try:
        diff = subprocess.run(["git", "diff", "--binary", "--no-color", "--no-ext-diff", "--no-textconv", base, head, "--"],
                              cwd=str(cwd), capture_output=True, timeout=120)
        if diff.returncode != 0 or not diff.stdout:
            return None
        pid = subprocess.run(["git", "patch-id", "--verbatim"], cwd=str(cwd), input=diff.stdout, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    parts = pid.stdout.split()
    return parts[0].decode("ascii", "replace") if pid.returncode == 0 and parts else None


def own_diff_at(r: dict, head: str):
    """R0 across a merge: the full sha of `head` when it is a strict ancestor of range `r`'s tip and the phase's own
    diff there (from merge-base(the tip's base, head), as `range_at` reads it) is the tip's own diff
    (`wf_record_own.same_own_diff`: patch-id outside the release files, their lines with the number base-in picks at the same level masked);
    else None (fail closed: a non-sha head, a git error, another diff)."""
    cwd, tip, tip_base = r["cwd"], r["head"], r["base"]
    if not (isinstance(head, str) and SHA_HEX_RE.fullmatch(head)):
        return None
    full = rev_parse(head, cwd)
    if full is None or full == tip or not is_ancestor(cwd, full, tip):
        return None
    base = tip_base if tip_base == EMPTY_TREE else merge_base(cwd, tip_base, full)
    if base is None or base == full:
        return None
    import wf_record_own  # late: the guard loads it (and wf_release) only for a head that is not the tip
    return full if wf_record_own.same_own_diff(cwd, base, full, tip_base, tip) else None


def git_has_path(cwd, sha: str, path: str) -> bool:
    try:
        return subprocess.run(["git", "cat-file", "-e", f"{sha}:./{path}"], cwd=str(cwd), capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _ok_out(proc) -> str:
    """A read-only git call's stripped stdout when it exited 0, else ''."""
    return proc.stdout.strip() if proc is not None and proc.returncode == 0 else ""


def rev_parse(ref: str, cwd):
    """The commit `ref` names in `cwd`, or None."""
    try:
        proc = subprocess.run(["git", "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=str(cwd), capture_output=True, text=True)
    except OSError:
        return None
    return _ok_out(proc) or None


# ------------------------------------------------------------------------------------------------- the base rule
# P40's base rule, here so the engine (`phase scope`, so `pr record` and the pass) and the guard hook read a phase's
# range from the one function; wf_repo_base keeps their old names.


def is_ancestor(path, older: str, newer: str) -> bool:
    try:
        return subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=str(path), capture_output=True).returncode == 0
    except OSError:
        return False


def repo_default_branch(path, configured=None):
    """D, the repo's integration branch NAME: the registry's `default_branch`, else `origin/HEAD`'s
    target, else a local `main`/`master`, else None."""
    if configured:
        return configured
    try:
        target = _ok_out(subprocess.run(["git", "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], cwd=str(path),
                                        capture_output=True, text=True))
    except OSError:
        return None
    if target.startswith("origin/") and len(target) > len("origin/"):
        return target[len("origin/"):]
    for cand in ("main", "master"):
        if rev_parse(f"refs/heads/{cand}", path):
            return cand
    return None


def default_merge_base(path, name: str, head: str):
    """merge-base(D, HEAD), D read as `origin/<name>` and as the local `<name>` (whichever exist):
    the newest of the two merge-bases, so a rebase onto a teammate's pushed commits and one onto a
    local-only default both count. None when neither ref exists or the histories are unrelated."""
    best = None
    for ref in (f"refs/remotes/origin/{name}", f"refs/heads/{name}"):
        if not rev_parse(ref, path):
            continue
        try:
            mb = _ok_out(subprocess.run(["git", "merge-base", ref, head], cwd=str(path), capture_output=True, text=True))
        except OSError:
            mb = ""
        if mb and (best is None or (mb != best and is_ancestor(path, best, mb))):
            best = mb
    return best


def patch_ids(path, *revs: str) -> list:
    """`[(commit, patch-id)]`, newest first, for `git log -p <revs>` (merges skipped), via
    `git patch-id --stable`. Bytes in and out: a binary or non-UTF-8 diff must not break the read."""
    try:
        log = subprocess.run(["git", "log", "-p", "--no-color", "--no-ext-diff", "--no-merges", "--format=commit %H", *revs],
                             cwd=str(path), capture_output=True, timeout=120)
        if log.returncode != 0 or not log.stdout:
            return []
        pid = subprocess.run(["git", "patch-id", "--stable"], cwd=str(path), input=log.stdout, capture_output=True, timeout=120)
    except Exception:  # noqa: BLE001 - no patch-id means no recovered copy: the rule falls back to its note
        return []
    pairs = []
    for line in pid.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) == 2:
            pairs.append((parts[1], parts[0]))
    return pairs


def resolve_base(path, created, default_branch=None, label: str = "created", branch=None, hint: str = "--base <sha>",
                 head=None) -> dict:
    """The base rule (P40 S1 §7; answers D35): where a repo's phase range starts. Returns
    `{"base", "rule", "kind", "note"}` -- `base` a commit sha, the empty tree, or None (unmeasurable);
    `rule` 1-5 (which step fired); `kind` the text phase scope prints in `base=... (...)`; `note` a
    caveat to print, or None. With D = `repo_default_branch(path, default_branch)`, HEAD = `head` (default the
    checkout's HEAD; the guard passes the commit a push sends) and mb = merge-base(D, HEAD):

    1. `created` null -> the empty tree when the repo now has commits;
    2. no D, or mb == HEAD (the work sits on the default branch) -> `created`;
    3. mb an ancestor of `created` (the branch carried pre-phase commits) -> `created`;
    4. `created` an ancestor of mb (the branch was rebased onto, or merged with, a newer default) -> mb;
    5. neither (a rebase rewrote `created` itself) -> the commit in mb..HEAD whose `patch-id --stable`
       equals `created`'s, else mb with a note. A `created` that is a merge commit (no patch-id) or no
       longer exists (pruned) takes the note path. Never raises."""
    head = rev_parse(head or "HEAD", path)
    if not created:
        if head:
            return {"base": EMPTY_TREE, "rule": 1, "kind": f"the empty tree: {label} is null (no commit at phase new)", "note": None}
        return {"base": None, "rule": 1, "kind": None, "note": "no commit at phase new, and still none"}
    commit = rev_parse(created, path)
    name = repo_default_branch(path, default_branch)
    mb = default_merge_base(path, name, head) if name and head else None
    if commit:
        if mb is None or mb == head:
            who = "host" if label.startswith("host_anchors") else "repo"
            return {"base": commit, "rule": 2, "kind": f"the {who} HEAD at phase new: {label}", "note": None}
        if mb == commit:  # P40.S6: a set's branch cut at (or reused from) its anchor -- rule 3's base, said plainly
            return {"base": commit, "rule": 3, "kind": f"{label}: where the branch leaves {name}", "note": None}
        if is_ancestor(path, mb, commit):
            return {"base": commit, "rule": 3, "kind": f"{label}; the branch carried pre-phase commits", "note": None}
        if is_ancestor(path, commit, mb):
            return {"base": mb, "rule": 4, "kind": f"merge-base with {name}: the branch moved past {label} {commit[:7]}, by a rebase onto or a merge of a newer {name}", "note": None}
    elif mb is None:
        return {"base": None, "rule": 5, "kind": None,
                "note": f"{label} {created} is not a commit here (rewritten and pruned?) and there is no default branch to fall back to"}
    if commit:
        own = dict(patch_ids(path, "-1", commit)).get(commit)
        if own:
            copies = [c for c, p in patch_ids(path, f"{mb}..{head}") if p == own]
            if copies:
                return {"base": copies[-1], "rule": 5, "kind": f"the rebased copy of {label} {commit[:7]}, matched by patch-id", "note": None}
    return {"base": mb, "rule": 5, "kind": f"merge-base with {name}: {label} {str(created)[:7]} was rewritten",
            "note": f"the phase's base commit was rewritten; the range may include pre-phase commits on {branch or 'HEAD'} -- pass {hint}"}


# ------------------------------------------------------------------------------------------- ranges and findings


def scope_ranges(entries: list) -> list:
    """Each repo range the caller read from `phase scope` (`{name, cwd, base, head, files, prefix}`, files
    repo-relative), completed with its added spans (None when the diff cannot be read)."""
    out = []
    for e in entries:
        r = dict(e)
        r.setdefault("prefix", "")
        r["added"] = git_added_spans(r["cwd"], r["base"], r["head"]) if r.get("files") else {}
        out.append(r)
    return out


def merge_base(cwd, a: str, b: str):
    try:
        return _ok_out(subprocess.run(["git", "merge-base", a, b], cwd=str(cwd), capture_output=True, text=True)) or None
    except OSError:
        return None


def authored(cwd, rev: str) -> set:
    """The non-merge commits of `rev` (a range or a commit) by who wrote them, when and what (author, author time,
    subject): a rebase keeps all three, so a commit and its rebased copy read the same."""
    try:
        proc = subprocess.run(["git", "log", "--no-merges", "--format=%an%x1f%ae%x1f%at%x1f%s", rev], cwd=str(cwd),
                              capture_output=True, text=True, errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return set(_ok_out(proc).splitlines())


def range_at(r: dict, head: str):
    """(range, None): range `r` read at another commit `head` of its repo (a findings file read before later commits,
    or before a rebase), or (None, why) when `head` is outside the phase's range. The base there is the base rule's at
    that head: merge-base(the tip's base, head), which is `created` before a rebase or merge of a newer default and the
    newer merge-base after it (the empty tree stays the empty tree). Outside: that base is `head` itself (the base, or
    a commit before it), or `head` is neither an ancestor of the tip nor holds a commit of the phase's (`authored`)."""
    cwd, name, tip_base = r["cwd"], r["name"], r["base"]
    base = tip_base if tip_base == EMPTY_TREE else merge_base(cwd, tip_base, head)
    if base is None:
        return None, f"its head {head[:12]} shares no history with {name}'s base {tip_base[:12]}"
    if base == head:
        return None, (f"its head {head[:12]} is {'the phase base' if head == tip_base else 'a commit before the phase base'} "
                      f"in {name}: it holds no line of the phase")
    def span(b, h):
        return h if b == EMPTY_TREE else f"{b}..{h}"

    if not is_ancestor(cwd, head, r["head"]) and not (authored(cwd, span(base, head)) & authored(cwd, span(tip_base, r["head"]))):
        return None, (f"its head {head[:12]} is not on the phase's history in {name}: no ancestor of the tip "
                      f"{r['head'][:12]}, and none of its commits is one of the phase's (author, time and subject)")
    added = git_added_spans(cwd, base, head)
    if added is None:
        return None, f"the diff {base[:12]}..{head[:12]} in {name} cannot be read"
    return dict(r, base=base, head=head, added=added, files=sorted(added), deleted=[], at=head[:7]), None


def findings_files(cr: dict) -> list:
    """`code_reader.files` as [{path, repo, head}] (a bare path names neither)."""
    out = []
    for f in cr.get("files") or []:
        if isinstance(f, dict):
            out.append({"path": f.get("path"), "repo": f.get("repo"), "head": f.get("head")})
        else:
            out.append({"path": f, "repo": None, "head": None})
    return out


def file_scope(entry: dict, ranges: list):
    """(ranges, head_named, why) one findings file is classified against: its repo's range (`repo`, else the name in
    `code-read-<repo>[-...].md`, else the one range; else every range, where a path must resolve in one repo), read at
    its head (`head`, else the first sha after the repo in its file name, lower-cased and held exactly as a `head`;
    else the range's tip, head_named False). `why` is None, or why the file cannot be placed (then no range, and R1
    refuses the file: the ruling's `lines` never decide). `ranges` holds only the repos the caller could read, so a repo with none may be
    one the phase changed whose range the caller dropped; the refusal names both causes."""
    stem = Path(str(entry["path"])).name
    stem = stem[:-3] if stem.endswith(".md") else stem
    tail = stem[len("code-read-"):] if stem.startswith("code-read-") else ""
    repo, head = entry.get("repo"), entry.get("head")
    names = ", ".join(r["name"] for r in ranges) or "none"
    if repo is None and tail:
        named = [r["name"] for r in ranges if tail == r["name"] or tail.startswith(r["name"] + "-")]
        repo = max(named, key=len) if named else None
    mine = ranges if repo is None else [r for r in ranges if r["name"] == repo]
    if not mine:
        return [], bool(head), (f"it read {repo}, which has no range here ({names}): the phase changed no file of {repo}, "
                                f"or this checkout cannot read its range ({repo} is outside this worktree set, or its "
                                f"checkout's HEAD holds no file of the phase)")
    unread = [r["name"] for r in mine if r.get("added") is None]
    if unread:
        return [], bool(head), f"the phase's diff in {', '.join(unread)} cannot be read"
    if head is None and tail:
        rest = tail[len(repo) + 1:] if repo and (tail == repo or tail.startswith(repo + "-")) else tail
        head = next((tok.lower() for tok in rest.split("-") if HEX_RE.fullmatch(tok.lower())), None)
    if head is None:
        return mine, False, None
    if len(mine) > 1:
        mine = [r for r in mine if rev_parse(head, r["cwd"])]
    if len(mine) != 1:
        return [], True, f"its head {str(head)[:12]} is a commit of {'none' if not mine else 'more than one'} of the repos read here ({names})"
    r = mine[0]
    if _head_matches(head, r["head"]):
        return [r], True, None
    full = rev_parse(head, r["cwd"])
    if full is None:
        return [], True, f"its head {str(head)[:12]} is not a commit of {r['name']}"
    at, why = range_at(r, full)
    return ([at], True, None) if at else ([], True, why)


def resolve_path(path: str, ranges: list):
    """(range, repo-relative path, how) for a finding's evidence path: an exact or prefixed changed file, else a
    unique suffix match among the changed files, else a file at a repo's head (a line it did not change), else None.
    A path that resolves the same way in more than one repo is ("ambiguous", [their names], None)."""
    def across(hits):
        names = list(dict.fromkeys(r["name"] for r, _ in hits))
        return ("ambiguous", names, None) if len(names) > 1 else None

    exact = []
    for r in ranges:
        if path in r["files"]:
            exact.append((r, path))
        elif r["prefix"] and path.startswith(r["prefix"]) and path[len(r["prefix"]):] in r["files"]:
            exact.append((r, path[len(r["prefix"]):]))
    if exact:
        return across(exact) or (exact[0][0], exact[0][1], "changed")
    hits = [(r, f) for r in ranges for f in r["files"] if f.endswith("/" + path) or (r["prefix"] + f).endswith("/" + path)]
    if across(hits):
        return across(hits)
    if len(hits) == 1:
        return hits[0][0], hits[0][1], "changed"
    at_head = []
    for r in ranges:
        rel = path[len(r["prefix"]):] if r["prefix"] and path.startswith(r["prefix"]) else path
        if git_has_path(r["cwd"], r["head"], rel):
            at_head.append((r, rel))
    return across(at_head) or ((at_head[0][0], at_head[0][1], "at-head") if at_head else None)


def classify(finding: dict, ranges: list):
    """('changed' | 'pre-existing', where) from the diff; ('ambiguous', why) when the path is a file of more than one
    repo; (None, why) when no evidence path parses or resolves."""
    if not finding.get("path"):
        return None, "no `path:line` evidence parses"
    hit = resolve_path(finding["path"], ranges)
    if hit is None:
        return None, f"{finding['path']} is no file the phase's repos hold"
    r, rel, _how = hit
    if r == "ambiguous":
        return "ambiguous", f"{finding['path']} is a file of {' and '.join(rel)}"
    lo, hi = finding["start"], finding["end"]
    at = f" at {r['at']}" if r.get("at") else ""
    for a, b in r["added"].get(rel, []):
        if a <= hi and lo <= b:
            return "changed", f"{r['prefix']}{rel}:{lo}{'-' + str(hi) if hi != lo else ''} (added hunk +{a},{b - a + 1}{at})"
    return "pre-existing", f"{r['prefix']}{rel}:{lo}{at}"
