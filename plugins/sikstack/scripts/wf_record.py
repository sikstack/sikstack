"""The pass record: `topics/review-record.json`, the one file a phase's review writes and the engine reads.

Pure: nothing here writes anything. It reads the record, a phase's findings files and slice files, and runs read-only
`git` (the diff's added hunks, a commit's time, a path at a commit, the base rule). The engine (`review --verdict pass`,
`gate open`, the close's pass step, `pr record`, `pr check`, `check`) and the guard hook import it; each caller builds
the scope (`ranges`) itself, both from the one base rule here (`resolve_base`), and prints the refusals this returns.

The record (each review dispatch, or an in-phase read-code, overwrites it whole):

    kind         review | read
    heads        {repo: sha}: the product tip each read covered (`host` for a single-repo install)
    code_reader  {"files": [<file>, ...]} or {"skipped": "operator: \"<words>\""}; a <file> is its path
                 ("topics/code-read.md") or {path, repo, head}: the repo it read and the commit it read (its `head`)
    rulings      [{file, id, ruling: upheld|rejected, why, lines: changed|pre-existing, outcome: fix|agenda|drop|decision,
                   by: <fix slice id>, change: shrink|add, run: <the acceptance command that exercised it>}]
    surfaces     [{name, files: [...], evidence: [paths]} | {name, files: [...], not_walked: "operator: \"<words>\""}]
    unchanged    [{slice, case, run, base, head}]
    claims       [{body, text, proof} | {body, none: "<why the body makes no behaviour claim>"}]

A findings file is classified against its own repo and the head it was read at: its `repo`, else the name in
`code-read-<repo>.md`, else the one repo the phase changed; its `head`, else the sha in its file name
(`code-read-<sha7>.md`, held exactly as a `head`), else the record's tip. Two files of one repo each name their head. At
an older head the diff runs from the base rule's base at that head (merge-base of the tip's base and that head), so a
read taken before a rebase sees only the phase's own lines. A file R1 cannot place (a repo with no range here, a head
that is no commit there, or one outside the phase's range: the base, a commit before it, or one not on the phase's
history) is refused; so is an upheld finding whose path is a file of more than one repo when its file names no repo.

The rules (each refusal is one line naming its rule and the offending item):

    R0  the record exists, is kind review (any kind for `pr record` and the guard), and heads equals the scope's tip
        in every repo the phase changed
    R1  every findings file is placed and every finding of it ruled; an upheld finding in lines the phase changed (the
        diff decides; the ruling's `lines` only when no evidence path parses or names a file a repo holds) is `fix` by a
        done fix slice of this phase, or on a required gate a `decision`, never `agenda` or `drop`
    L2  a ruling `fix` with `change: add` carries `run`
    R2  every user-surface file the phase changed is covered by a surface with playwright-cli evidence newer than the
        head commit, or with the operator's words
    R3  every done implementation or fix slice whose plan's `## Claims and contracts` does not hold the item
        `Unchanged: none -- <why>` has an unchanged entry, its base and head results non-empty and equal
    R4  every done implementation or fix slice's result.md has a `claims` field
    L1  ... and no `External contract` item in those claims is marked `unread` with no run and no vendor URL
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
from pathlib import Path

RECORD_REL = "topics/review-record.json"
KINDS = ("review", "read")
RULINGS = ("upheld", "rejected")
LINES = ("changed", "pre-existing")
OUTCOMES = ("fix", "agenda", "drop", "decision")
CHANGES = ("shrink", "add")
TOP_KEYS = ("kind", "heads", "code_reader", "rulings", "surfaces", "unchanged", "claims")
RULING_KEYS = ("file", "id", "ruling", "why", "lines", "outcome", "by", "change", "run")
SURFACE_KEYS = ("name", "files", "evidence", "not_walked")
UNCHANGED_KEYS = ("slice", "case", "run", "base", "head")
CLAIM_KEYS = ("body", "text", "proof", "none")
FILE_KEYS = ("path", "repo", "head")
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # `git hash-object -t tree /dev/null`
EVIDENCE_EXTS = (".png", ".jpg", ".jpeg", ".yml", ".yaml")
CLAIMS_KINDS = ("implementation", "fix")
OPERATOR_WORDS_RE = re.compile(r'operator:\s*".*\S.*"', re.S)
SHA_RE = re.compile(r"[0-9a-f]{7,64}")

# The default user-surface globs (P125 breakdown (a): every engine-only PR of the last 12 scored 0, every web PR > 0).
# `[review] surfaces` in config.toml replaces SURFACES (`surfaces = []`: the product has no browser surface);
# `[review] not_surfaces` adds to NOT_SURFACES. A pattern matches the repo-relative path or the host-relative one.
SURFACES = ("*.tsx", "*.jsx", "*.vue", "*.svelte", "*.astro", "*.html", "*.htm", "*.css", "*.scss", "*.sass", "*.less",
            "*.erb", "*.hbs", "*.html.j2", "*.html.jinja*", "*.ejs", "*.twig", "*.liquid", "*.mdx")
NOT_SURFACES = ("*.test.*", "*.spec.*", "*/__tests__/*", "tests/*", "*/tests/*", "test/*", "*/test/*", "e2e/*", "*/e2e/*",
                "*.stories.*", "*/fixtures/*", "fixtures/*", "*/design/*", "design/*")

FINDING_HEAD_RE = re.compile(r"^###[ \t]+(C\d+)[ \t]+·[ \t]+(.+)$", re.M)
EVIDENCE_RE = re.compile(r"\*{0,2}Evidence[:.]\*{0,2}")
PATH_LINE_RE = re.compile(r"(?<![\w./-])`?((?:[\w.-]+/)*[\w.-]+\.\w+):(\d+)(?:-(\d+))?")
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
CLAIMS_SECTION_RE = re.compile(r"^##[ \t]+Claims and contracts[ \t]*$", re.M | re.I)  # the adapter's CLAIMS_RE
UNCHANGED_NONE_RE = re.compile(r"^[ \t]*(?:[-*+][ \t]+|\d+[.)][ \t]+)?\**Unchanged\**[ \t]*:?\**[ \t]*none\s*(?:—|–|--|-)\s*\S",
                               re.I | re.M)
CLAIMS_FIELD_RE = re.compile(r"^([ \t]*)(?:[-*][ \t]+)?\**claims\**[ \t]*:", re.I | re.M)
CONTRACT_ITEM_RE = re.compile(r"^([ \t]*)(?:[-*+][ \t]+|\d+[.)][ \t]+)?\**External contracts?\b\**[ \t]*:?\**[ \t]*(.*)$", re.I)
CONTRACT_READ_RE = re.compile(r"\brun:|https?://", re.I)  # the adapter's CONTRACT_RUN_RE
LIST_ITEM_RE = re.compile(r"^([ \t]*)(?:[-*+]|\d+[.)])[ \t]+")
UNREAD_RE = re.compile(r"\bunread\b", re.I)
HEX_RE = re.compile(r"[0-9a-f]{7,40}")
TOML_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}
TEST_PATH_RE = re.compile(r"(^|/)(tests?|specs?|__tests__|e2e)/|(^|/)test_[^/]*$|_test\.[^/]+$|\.(test|spec)\.[^/]+$")


# ---------------------------------------------------------------------------------------------------- the record


def load(path: Path):
    """(record, None), (None, None) when the file is absent, or (None, why) when it cannot be read as a JSON object."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"cannot be read ({exc})"
    try:
        rec = json.loads(text)
    except ValueError as exc:
        return None, f"is not JSON ({exc})"
    if not isinstance(rec, dict):
        return None, "is not a JSON object"
    return rec, None


def _str(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def operator_words(v) -> bool:
    return isinstance(v, str) and bool(OPERATOR_WORDS_RE.fullmatch(v.strip()))


def shape_problems(rec) -> list:
    """Every way the record's shape is wrong, one line each (empty: the shape holds). `check` prints these."""
    if not isinstance(rec, dict):
        return ["is not a JSON object"]
    out = [f"unknown key {k!r} (expected {', '.join(TOP_KEYS)})" for k in rec if k not in TOP_KEYS]
    if rec.get("kind") not in KINDS:
        out.append(f"kind {rec.get('kind')!r}: expected review or read")
    heads = rec.get("heads")
    if not isinstance(heads, dict) or not heads:
        out.append("heads: expected {repo: sha}, at least one (host for a single-repo install)")
    else:
        out += [f"heads.{k}: {v!r} is not a commit sha" for k, v in heads.items() if not (isinstance(v, str) and SHA_RE.fullmatch(v))]
    cr = rec.get("code_reader")
    if not isinstance(cr, dict) or len(cr) != 1 or not ({"files", "skipped"} & set(cr)):
        out.append('code_reader: expected {"files": [...]} or {"skipped": "operator: \\"<words>\\""}')
    elif "files" in cr and not isinstance(cr["files"], list):
        out.append("code_reader.files: expected a list of findings files (a path, or {path, repo, head})")
    elif "files" in cr:
        for i, f in enumerate(cr["files"]):
            if isinstance(f, dict):
                out += [f"code_reader.files[{i}]: unknown key {k!r} (expected {', '.join(FILE_KEYS)})" for k in f if k not in FILE_KEYS]
                if not _str(f.get("path")):
                    out.append(f"code_reader.files[{i}]: needs path (the findings file)")
                if "repo" in f and not _str(f["repo"]):
                    out.append(f"code_reader.files[{i}]: repo: expected the name of the repo it read")
                if "head" in f and not (isinstance(f["head"], str) and SHA_RE.fullmatch(f["head"])):
                    out.append(f"code_reader.files[{i}]: head {f['head']!r} is not a commit sha")
            elif not _str(f):
                out.append(f"code_reader.files[{i}]: expected a findings file path, or {{path, repo, head}}")
    elif "skipped" in cr and not operator_words(cr["skipped"]):
        out.append(f'code_reader.skipped {cr["skipped"]!r}: expected operator: "<their words>"')
    for key, keys, check in (("rulings", RULING_KEYS, _ruling_problems), ("surfaces", SURFACE_KEYS, _surface_problems),
                             ("unchanged", UNCHANGED_KEYS, _unchanged_problems), ("claims", CLAIM_KEYS, _claim_problems)):
        items = rec.get(key, [])
        if not isinstance(items, list):
            out.append(f"{key}: expected a list")
            continue
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                out.append(f"{key}[{i}]: expected an object")
                continue
            out += [f"{key}[{i}]: unknown key {k!r}" for k in item if k not in keys]
            out += [f"{key}[{i}]: {p}" for p in check(item)]
    return out


def _ruling_problems(r: dict) -> list:
    out = []
    if not _str(r.get("file")) or not _str(r.get("id")):
        out.append("needs file and id (the findings file and the finding's Cnn)")
    if r.get("ruling") not in RULINGS:
        out.append(f"ruling {r.get('ruling')!r}: expected upheld or rejected")
    if r.get("ruling") == "rejected" and not _str(r.get("why")):
        out.append("a rejected finding needs why")
    for key, allowed in (("lines", LINES), ("outcome", OUTCOMES), ("change", CHANGES)):
        if key in r and r[key] not in allowed:
            out.append(f"{key} {r[key]!r}: expected one of {', '.join(allowed)}")
    for key in ("by", "run", "why"):
        if key in r and r[key] is not None and not isinstance(r[key], str):
            out.append(f"{key}: expected a string")
    return out


def _surface_problems(s: dict) -> list:
    out = []
    if not _str(s.get("name")):
        out.append("needs a name")
    if not (isinstance(s.get("files"), list) and all(_str(f) for f in s["files"])):
        out.append("files: expected a list of paths")
    has_ev, has_nw = "evidence" in s, "not_walked" in s
    if has_ev == has_nw:
        out.append('needs evidence: [paths] or not_walked: "operator: \\"<words>\\"", one of them')
    elif has_ev and not (isinstance(s["evidence"], list) and s["evidence"] and all(_str(e) for e in s["evidence"])):
        out.append("evidence: expected a non-empty list of paths")
    elif has_nw and not operator_words(s["not_walked"]):
        out.append(f'not_walked {s["not_walked"]!r}: expected operator: "<their words>"')
    return out


def _unchanged_problems(u: dict) -> list:
    return [f"{k}: expected a string" for k in UNCHANGED_KEYS if not isinstance(u.get(k), str)]


def _claim_problems(c: dict) -> list:
    if "none" in c:  # {body, none: "<why>"}: the body truthfully makes no behaviour claim
        out = [] if _str(c["none"]) else ["none: expected why the body makes no behaviour claim"]
        out += [f"{k}: a none entry has no {k}" for k in ("text", "proof") if k in c]
    else:
        out = [f"{k}: expected a non-empty string" for k in ("text", "proof") if not _str(c.get(k))]
    if "body" in c and c["body"] is not None and not isinstance(c["body"], str):
        out.append("body: expected a string")
    return out


# ------------------------------------------------------------------------------------- findings and changed lines


def parse_findings(text: str) -> list:
    """The findings of a code reader's file: `### Cnn · lens · severity · status` headings, each with the first
    `path:line[-line]` after its `Evidence:` / `Evidence.` marker (path, start, end; None when none parses)."""
    heads = [m for m in FINDING_HEAD_RE.finditer(text) if len(m.group(2).split(" · ")) >= 3]
    out = []
    for i, m in enumerate(heads):
        lens, severity, status = (p.strip() for p in m.group(2).split(" · ", 2))
        body = text[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        nxt = re.search(r"^#{1,3}[ \t]", body, re.M)  # a section heading ends the finding
        if nxt:
            body = body[:nxt.start()]
        ev = EVIDENCE_RE.search(body)
        pm = PATH_LINE_RE.search(body, ev.end()) if ev else None
        path = start = end = None
        if pm:
            path, start = pm.group(1), int(pm.group(2))
            end = int(pm.group(3) or pm.group(2))
            if end < start:
                start, end = end, start
        out.append({"id": m.group(1), "lens": lens, "severity": severity.split()[0] if severity else "", "status": status,
                    "path": path, "start": start, "end": end})
    return out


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


def git_commit_time(cwd, sha: str):
    try:
        proc = subprocess.run(["git", "show", "-s", "--format=%ct", sha], cwd=str(cwd), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = proc.stdout.strip()
    return int(out) if proc.returncode == 0 and out.isdigit() else None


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
# range from the one function; wf_git imports these under its old names.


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
    repo-relative), completed with its added spans (None when the diff cannot be read) and head time."""
    out = []
    for e in entries:
        r = dict(e)
        r.setdefault("prefix", "")
        r["added"] = git_added_spans(r["cwd"], r["base"], r["head"]) if r.get("files") else {}
        r["head_time"] = git_commit_time(r["cwd"], r["head"])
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


# ---------------------------------------------------------------------------------------------------- the config


REVIEW_HEADER_RE = re.compile(r"[ \t]*\[[ \t]*review[ \t]*\][ \t]*(#.*)?")
TABLE_HEADER_RE = re.compile(r"[ \t]*\[\[?[ \t]*[A-Za-z0-9_.\"' -]+\]\]?[ \t]*(#.*)?")


def read_review_config(text: str, use_tomllib: bool = True) -> dict:
    """config.toml's [review] table: {surfaces: list | None, not_surfaces: list}, each key a TOML array of strings
    (basic or literal, on one line or several, comments and a trailing comma allowed). Read by `tomllib` (Python 3.11+),
    else by `_toml_review` (the same subset). Raises ValueError on a value it cannot read. Lines split on TOML's
    newlines only (LF or CRLF): in `text`, a lone CR stays for both readers to refuse, and U+2028 or U+0085 stays in its
    string. The engine's caller (`wf_git._pass_record_config`) reads config.toml with universal newlines, which turn a
    lone CR into LF first, so the engine never refuses one; only a caller passing raw text does."""
    out = {"surfaces": None, "not_surfaces": []}
    lines = re.split(r"\r?\n", text or "")
    start = next((i for i, ln in enumerate(lines) if REVIEW_HEADER_RE.fullmatch(ln)), None)
    if start is None:
        return out
    end = next((j for j in range(start + 1, len(lines)) if TABLE_HEADER_RE.fullmatch(lines[j])), len(lines))
    body = "\n".join(lines[start + 1:end]) + "\n"
    try:
        import tomllib  # noqa: PLC0415 - Python 3.11+
    except ImportError:
        tomllib = None
    if tomllib is not None and use_tomllib:
        try:
            table = tomllib.loads(body)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"[review]: not valid TOML ({exc})") from None
    else:
        table = _toml_review(body)
    for key, value in table.items():
        if key not in ("surfaces", "not_surfaces"):
            raise ValueError(f"[review]: unknown key {key!r} (surfaces, not_surfaces)")
        if not (isinstance(value, list) and all(isinstance(g, str) for g in value)):
            raise ValueError(f"[review] {key}: expected a list of globs (TOML strings), got {value!r}")
        out[key] = value
    return out


def _toml_review(body: str) -> dict:
    """The [review] table's body (read_review_config's lines, joined by LF) read as TOML `key = [strings]` lines without
    tomllib, as TOML 1.0 reads them: bare or quoted keys; arrays over several lines; basic strings ("...", TOML
    escapes), literal strings ('...') and their multi-line forms (\"\"\"...\"\"\", '''...'''); `#` comments anywhere
    outside a string; a trailing comma. Anything else (a control character, CR included, or an unknown escape) raises
    ValueError. Test 53 runs it with no tomllib."""
    out, i, n = {}, 0, len(body)

    def bad_char(c) -> bool:  # TOML: no control character but tab in a string or a comment
        return (c < " " and c != "\t") or c == "\x7f"

    def skip(ws_only=False):
        nonlocal i
        while i < n:
            if body[i] in " \t":
                i += 1
            elif not ws_only and body[i] == "\n":
                i += 1
            elif body[i] == "#":
                while i < n and body[i] != "\n":
                    if bad_char(body[i]):
                        raise ValueError(f"[review]: a control character {body[i]!r} in a comment")
                    i += 1
            else:
                return

    def string(key=False):
        nonlocal i
        q, start = body[i], i
        multi = body.startswith(q * 3, i)
        if multi and key:
            raise ValueError("[review]: a multi-line string is not a key")
        j = i + (3 if multi else 1)
        if multi:  # a newline right after the opening delimiter is trimmed
            j += 1 if body.startswith("\n", j) else 0
        chars = []
        while True:
            if j >= n:
                raise ValueError(f"[review]: an unterminated string at {body[start:j][:40]!r}")
            c = body[j]
            if multi and body.startswith(q * 3, j):
                k = j + 3
                while k < n and k < j + 5 and body[k] == q:  # up to two more quotes end the string's own text
                    k += 1
                chars.append(q * (k - j - 3))
                i = k
                return "".join(chars)
            if not multi and c == q:
                i = j + 1
                return "".join(chars)
            if c == "\n":
                if not multi:
                    raise ValueError(f"[review]: an unterminated string at {body[start:j][:40]!r}")
                chars.append(c)
                j += 1
            elif c == "\\" and q == '"':
                esc = body[j + 1:j + 2]
                k = j + 1
                while multi and k < n and body[k] in " \t":
                    k += 1
                if multi and body.startswith("\n", k):  # a line-ending backslash
                    while k < n and body[k] in " \t\n":
                        k += 1
                    j = k
                elif esc in TOML_ESCAPES:
                    chars.append(TOML_ESCAPES[esc])
                    j += 2
                elif esc in ("u", "U"):
                    width = 4 if esc == "u" else 8
                    digits = body[j + 2:j + 2 + width]
                    cp = int(digits, 16) if re.fullmatch(r"[0-9A-Fa-f]{%d}" % width, digits) else -1
                    if cp < 0 or 0xD800 <= cp <= 0xDFFF or cp > 0x10FFFF:
                        raise ValueError(f"[review]: cannot read the escape \\{esc}{digits!s} in {body[start:j + 2 + width][:40]!r}")
                    chars.append(chr(cp))
                    j += 2 + width
                else:
                    raise ValueError(f"[review]: cannot read the escape \\{esc} in {body[start:j + 2][:40]!r}")
            elif bad_char(c):
                raise ValueError(f"[review]: a control character {c!r} in the string {body[start:j][:40]!r}")
            else:
                chars.append(c)
                j += 1

    while True:
        skip()
        if i >= n:
            return out
        if body[i] in "\"'":
            key = string(key=True)
        else:
            m = re.compile(r"[A-Za-z0-9_-]+").match(body, i)
            if not m:
                raise ValueError(f"[review]: cannot read {body[i:].split(chr(10))[0]!r}")
            key, i = m.group(0), m.end()
        skip(ws_only=True)
        if i >= n or body[i] != "=":
            raise ValueError(f"[review] {key}: expected `{key} = [...]`")
        i += 1
        skip(ws_only=True)
        if i >= n or body[i] != "[":
            rest = body[i:].split("\n")[0]
            raise ValueError(f"[review] {key}: expected a list of globs (TOML strings), got {rest!r}")
        i += 1
        items = []
        while True:
            skip()
            if i >= n:
                raise ValueError(f"[review] {key}: the list has no closing ]")
            if body[i] == "]":
                i += 1
                break
            if body[i] not in "\"'":
                raise ValueError(f"[review] {key}: expected a list of globs (TOML strings), got {body[i:].split(chr(10))[0]!r}")
            items.append(string())
            skip()
            if i < n and body[i] == ",":
                i += 1
            elif i < n and body[i] != "]":
                raise ValueError(f"[review] {key}: expected , or ] after {items[-1]!r}")
        if key in out:
            raise ValueError(f"[review]: {key} is set twice")
        out[key] = items
        skip(ws_only=True)
        if i < n and body[i] != "\n":
            raise ValueError(f"[review] {key}: unexpected text after the list: {body[i:].split(chr(10))[0]!r}")


def is_surface(paths, config: dict) -> bool:
    """True when any of `paths` (one file's repo-relative and host-relative forms) is a user surface."""
    globs = SURFACES if config.get("surfaces") is None else tuple(config["surfaces"])
    nots = NOT_SURFACES + tuple(config.get("not_surfaces") or ())
    return (any(fnmatch.fnmatch(p, g) for p in paths for g in globs)
            and not any(fnmatch.fnmatch(p, g) for p in paths for g in nots))


# ------------------------------------------------------------------------------------------------- slice files


def phase_slices(pdir: Path) -> list:
    """[{id, kind, status, plan, result}] for the phase's slices (plan/result text, '' when absent)."""
    out = []
    sroot = Path(pdir) / "slices"
    for sdir in sorted(sroot.iterdir()) if sroot.is_dir() else []:
        try:
            data = json.loads((sdir / "slice.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        texts = {}
        for name in ("plan", "result"):
            try:
                texts[name] = (sdir / f"{name}.md").read_text(encoding="utf-8")
            except OSError:
                texts[name] = ""
        out.append({"id": data.get("id"), "kind": data.get("kind"), "status": data.get("status"), **texts})
    return out


def claims_block(result_text: str):
    """The `claims` field of a result.md (its line and the lines under it), or None when it has none."""
    m = CLAIMS_FIELD_RE.search(result_text or "")
    if not m:
        return None
    indent = len(m.group(1).expandtabs())
    rest = result_text[m.start():].splitlines()
    block = [rest[0]]
    for line in rest[1:]:
        if line.strip() and len(line) - len(line.lstrip(" \t")) <= indent:
            break
        block.append(line)
    return "\n".join(block)


# ------------------------------------------------------------------------------------------------------ the rules


def _short(text, n=120) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _head_matches(recorded, actual) -> bool:
    return isinstance(recorded, str) and isinstance(actual, str) and len(recorded) >= 7 and actual.startswith(recorded)


def check(rec, *, phase: str, pdir: Path, ranges: list, slices: list, required_gate: bool, config: dict,
          rules=("R0", "R1", "R2", "R3", "R4"), any_kind: bool = False) -> list:
    """The refusals for `rec` (None: no record) on this phase, one line each; empty: the record holds.

    `ranges`: scope_ranges() of the repos the phase changed. `slices`: phase_slices(). `config`: read_review_config().
    `rules` picks the rules (`pr record` and the guard: R0 with any_kind, and R1, which carries L2)."""
    if rec is None:
        return [f"R0: no {RECORD_REL}: the review writes it (kind: review, heads at the tip, every finding ruled)"]
    problems = shape_problems(rec)
    if problems:
        return [f"R0: {RECORD_REL} is malformed: {p}" for p in problems]
    out = []
    if "R0" in rules:
        if not any_kind and rec.get("kind") != "review":
            out.append(f"R0: {RECORD_REL} is kind {rec.get('kind')}: the pass needs the review's record (kind: review)")
        heads = rec.get("heads") or {}
        for r in ranges:
            got = heads.get(r["name"])
            if got is None:
                out.append(f"R0: heads names no {r['name']}: the record covers {', '.join(sorted(heads)) or 'no repo'}, the phase changed {r['name']} at {r['head'][:12]}")
            elif not _head_matches(got, r["head"]):
                out.append(f"R0: heads.{r['name']} is {got[:12]}, the phase's tip is {r['head'][:12]}: the record is for an older commit; re-read the tip and rewrite it")
    if "R1" in rules:
        out += _r1(rec, phase=phase, pdir=pdir, ranges=ranges, slices=slices, required_gate=required_gate)
    if "R2" in rules:
        out += _r2(rec, pdir=pdir, ranges=ranges, config=config)
    if "R3" in rules or "R4" in rules:
        done = [s for s in slices if s.get("kind") in CLAIMS_KINDS and s.get("status") == "done"]
        if "R3" in rules:
            out += _r3(rec, done)
        if "R4" in rules:
            out += _r4(done)
    return out


def _r1(rec, *, phase, pdir, ranges, slices, required_gate) -> list:
    out = []
    cr = rec["code_reader"]
    rulings = rec.get("rulings") or []
    by_key = {}
    for r in rulings:
        by_key.setdefault((r["file"], r["id"]), r)
    known, files = set(), findings_files(cr)
    headless = {}
    if "files" in cr:
        if not cr["files"]:
            out.append('R1: code_reader lists no findings file: the blind read writes one, or code_reader is {"skipped": "operator: \\"<words>\\""}')
        for entry in files:
            rel = entry["path"]
            fpath = Path(rel) if os.path.isabs(rel) else Path(pdir) / rel
            try:
                text = fpath.read_text(encoding="utf-8")
            except OSError:
                out.append(f'R1: findings file {rel} is missing: the code reader writes it, or code_reader is {{"skipped": "operator: \\"<words>\\""}}')
                continue
            scope, named, why = file_scope(entry, ranges)
            if why:
                out.append(f"R1: findings file {rel} cannot be placed: {why}: name the repo it read (repo) and the commit "
                           f"it read (head), a commit of the phase's range, so the diff decides its lines")
            if not named and len(scope) == 1:
                headless.setdefault(scope[0]["name"], []).append(rel)
            findings = parse_findings(text)
            unruled = [f["id"] for f in findings if (rel, f["id"]) not in by_key]
            if unruled:
                out.append(f"R1: {rel}: {', '.join(unruled)} unruled: rule every finding (upheld or rejected with why)")
            for f in findings:
                known.add((rel, f["id"]))
                r = by_key.get((rel, f["id"]))
                if r is not None:
                    out += _r1_finding(f, r, rel, phase=phase, ranges=scope, placed=not why, slices=slices,
                                       required_gate=required_gate)
    for repo, rels in headless.items():
        if len(rels) > 1:
            out.append(f"R1: {', '.join(rels)} are findings files of {repo} that name no head: write each as "
                       f'{{"path": ..., "repo": "{repo}", "head": "<the commit it read>"}}, so each finding is classified '
                       f"against the lines that read saw")
    paths = [e["path"] for e in files]
    for r in rulings:
        if (r["file"], r["id"]) not in known and r["file"] in paths and Path(pdir, r["file"]).is_file():
            out.append(f"R1: the ruling for {r['id']} names no finding in {r['file']}")
        if r.get("outcome") == "fix" and r.get("change") == "add" and not _str(r.get("run")):
            out.append(f"L2: {r['id']} ({r['file']}) is a suggestion ruled fix with change: add and no run: an adding suggestion is "
                       f"taken only with the acceptance command that exercised the real behaviour (run)")
    return out


def _r1_finding(f, r, rel, *, phase, ranges, placed, slices, required_gate) -> list:
    """R1 for one ruled finding. A finding of a file that is not `placed` (refused once, by _r1) gets only its outcome
    and fix-slice checks: no line rule runs on a file the diff cannot place."""
    if r["ruling"] == "rejected":
        return []
    name = f"{f['id']} ({rel})"
    outcome = r.get("outcome")
    if outcome is None:
        return [f"R1: {name} is upheld with no outcome: fix, agenda, drop or decision"]
    out = _fix_slice(f, r, name, phase, slices) if outcome == "fix" else []
    if not placed or outcome == "fix" or (outcome == "decision" and required_gate):
        return out  # the lines decide nothing here
    lines, where = classify(f, ranges)
    said = r.get("lines")
    if lines == "ambiguous":
        return out + [f"R1: {name} is upheld and ruled {outcome}, but {where} and {rel} names no repo: write it as "
                      f'{{"path": "{rel}", "repo": "<the repo it read>", "head": "<the commit it read>"}}, so the diff decides its lines']
    if lines is None:
        lines = said or "changed"
        where = f"{where}; the ruling's lines: {said or 'none, so changed'}"
    if lines == "changed" and outcome in ("agenda", "drop"):
        note = " (the ruling says pre-existing; the diff decides)" if said == "pre-existing" and "added hunk" in where else ""
        alt = " or, on this required gate, a decision for the walkthrough" if required_gate else ""
        out.append(f"R1: {name} is upheld in lines the phase changed, {where}{note}, and ruled {outcome}: "
                   f"fix it in this round (outcome fix, by a done fix slice){alt}")
    elif lines == "changed" and outcome == "decision" and not required_gate:
        out.append(f"R1: {name} is upheld in lines the phase changed, {where}, and ruled decision, but the gate is not required: "
                   f"fix it in this round (outcome fix, by a done fix slice)")
    return out


def _fix_slice(f, r, name, phase, slices) -> list:
    by = r.get("by")
    if not _str(by):
        return [f"R1: {name} is ruled fix with no by: name the fix slice of this phase that fixed it"]
    s = next((s for s in slices if s.get("id") == by), None)
    if s is None:
        return [f"R1: {name} is ruled fix by {by}, which is no slice of {phase}"]
    if s.get("kind") != "fix":
        return [f"R1: {name} is ruled fix by {by}, a {s.get('kind')} slice: a fix slice fixes it"]
    if s.get("status") != "done":
        return [f"R1: {name} is ruled fix by {by}, which is {s.get('status')}, not done"]
    return []


def _r2(rec, *, pdir, ranges, config) -> list:
    out = []
    surfaces = rec.get("surfaces") or []
    covered = {}
    for s in surfaces:
        for f in s["files"]:
            covered.setdefault(f, []).append(s)
    for r in ranges:
        for f in r["files"]:
            if f in r.get("deleted", ()) or not is_surface((f, r["prefix"] + f), config):
                continue  # a deleted file has no page to walk; its surface shows in the files that changed with it
            if f not in covered and (r["prefix"] + f) not in covered:
                out.append(f"R2: {r['prefix']}{f} is a user surface the phase changed and no surface covers it: walk it with "
                           f'playwright-cli and list the evidence, or not_walked: "operator: \\"<words>\\""')
    newest = max((r["head_time"] for r in ranges if r.get("head_time")), default=None)
    # a relative evidence path is read from the phase folder, then the workspace (.sikstack/), then the folder holding it
    roots = [Path(pdir)] + [Path(pdir).parents[k] for k in (3, 4) if len(Path(pdir).parents) > k]
    for s in surfaces:
        for ev in s.get("evidence") or []:
            p = Path(ev) if os.path.isabs(ev) else next((root / ev for root in roots if (root / ev).is_file()), Path(pdir) / ev)
            if Path(ev).suffix.lower() not in EVIDENCE_EXTS:
                out.append(f"R2: surface {s['name']!r} evidence {ev} is not a playwright-cli screenshot or snapshot ({' '.join(EVIDENCE_EXTS)})")
            elif not p.is_file():
                out.append(f"R2: surface {s['name']!r} evidence {ev} does not exist")
            elif newest is not None and p.stat().st_mtime <= newest:
                out.append(f"R2: surface {s['name']!r} evidence {ev} is stale: written before the head commit; walk the tip again")
    return out


def _r3(rec, done: list) -> list:
    out = []
    entries = rec.get("unchanged") or []
    for s in done:
        if unchanged_none(s.get("plan") or ""):
            continue
        mine = [u for u in entries if u["slice"] == s["id"]]
        if not mine:
            out.append(f"R3: {s['id']} has no unchanged entry: run its plan's unchanged case on the base and the head and record "
                       f"{{slice, case, run, base, head}} (or its plan's ## Claims and contracts says Unchanged: none -- <why>)")
        for u in mine:
            base, head = u["base"].strip(), u["head"].strip()
            if not base or not head:
                out.append(f"R3: {s['id']}'s unchanged case {_short(u['case'], 60)!r} has an empty {'base' if not base else 'head'} result")
            elif base != head:
                out.append(f"R3: {s['id']}'s unchanged case {_short(u['case'], 60)!r} differs: base={_short(base)!r} head={_short(head)!r}")
    return out


def _r4(done: list) -> list:
    out = []
    for s in done:
        block = claims_block(s.get("result") or "")
        if block is None:
            out.append(f"R4: {s['id']}'s result.md has no claims field: list each claim with the run behind it")
            continue
        for item in unread_contracts(block):
            out.append(f"L1: {s['id']}'s claims list an external contract still unread: {_short(item)!r}: "
                       f"name its run (run: <command> -> <what it printed>) or the vendor's page")
    return out


def unchanged_none(plan: str) -> bool:
    """True when the plan's own `## Claims and contracts` holds the item `Unchanged: none -- <why>` (a quotation of
    it elsewhere, or mid-line, does not count)."""
    m = CLAIMS_SECTION_RE.search(plan or "")
    if not m:
        return False
    section = plan[m.end():]
    nxt = re.search(r"^##[ \t]", section, re.M)
    return bool(UNCHANGED_NONE_RE.search(section[:nxt.start()] if nxt else section))


def _item(lines: list, i: int, indent: int) -> list:
    """Line i and its continuation: the lines after it indented deeper than `indent` (blank lines kept)."""
    out = [lines[i]]
    for line in lines[i + 1:]:
        if line.strip() and len(line) - len(line.lstrip(" \t")) <= indent:
            break
        out.append(line)
    return out


def unread_contracts(block: str) -> list:
    """The `External contract` items of a claims block still unread: marked `unread`, naming no run (`run:`) and no
    vendor URL, and not `none`. A bare `External contracts:` heading's nested items are each one contract."""
    lines = (block or "").splitlines()
    out = []
    for i, line in enumerate(lines):
        m = CONTRACT_ITEM_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1).expandtabs())
        item = _item(lines, i, indent)
        what = m.group(2).replace("**", "").strip()
        parts = [item]
        if not what and len(item) > 1:
            subs = [j for j in range(1, len(item)) if LIST_ITEM_RE.match(item[j])]
            if subs:
                sub_indent = min(len(LIST_ITEM_RE.match(item[j]).group(1).expandtabs()) for j in subs)
                parts = [_item(item, j, sub_indent) for j in subs
                         if len(LIST_ITEM_RE.match(item[j]).group(1).expandtabs()) == sub_indent]
        for part in parts:
            text = " ".join(" ".join(part).split())
            head = CONTRACT_ITEM_RE.match(part[0])
            own = (head.group(2) if head else LIST_ITEM_RE.sub("", part[0])).replace("**", "").strip()
            if re.match(r"none\b", own, re.I) or CONTRACT_READ_RE.search(text) or not UNREAD_RE.search(text):
                continue
            out.append(text.replace("**", "").lstrip("-*+ "))
    return out


# ------------------------------------------------------------------------------------------------ pr check claims


def _norm(text: str) -> str:
    return " ".join(str(text).replace("`", "").replace("*", "").split()).lower()


def proof_path(proof: str) -> str:
    """The file a proof names: `path`, `path:12`, `path:12-20` or `path::test_name` all name `path`."""
    p = proof.strip().strip("`")
    p = p.split("::", 1)[0]
    return re.sub(r":\d+(?:-\d+)?$", "", p).strip()


def check_claims(rec, *, body_names: tuple, body_text: str, changed: set, at_head, other_bodies: tuple = ()) -> tuple:
    """(lines, ok) for `pr check`'s claims= on a phase's body: each R.claims entry for this body quotes the body and
    names a proof that is a changed file or a test at head (`at_head(path)` -> bool); `{body, none: "<why>"}` says the
    body makes no behaviour claim; a body with no entry fails. An entry naming no body is this body's on a one-body
    phase; with `other_bodies` (the phase's other bodies' texts) it is the entry of each body that quotes it, and of
    this one when none does."""
    if rec is None:
        return [f"claims=fail (no {RECORD_REL}: each behaviour claim the body makes goes in R.claims with its proof)"], False
    body = _norm(body_text)
    others = [_norm(t) for t in other_bodies]

    def mine(c) -> bool:
        if _str(c.get("body")):
            return c["body"].strip() in body_names
        if not others or "none" in c:
            return True
        quote = _norm(c.get("text") or "")
        return quote in body or not any(quote in o for o in others)

    entries = [c for c in (rec.get("claims") or []) if isinstance(c, dict) and mine(c)]
    nones = [c for c in entries if "none" in c]
    claims = [c for c in entries if "none" not in c]
    if not entries:
        return [f"claims=fail (R.claims has no entry for {body_names[0]}: quote each behaviour claim the body makes, with its proof; "
                f'or {{"body": "{body_names[0]}", "none": "<why>"}} when it makes none)'], False
    if nones and claims:
        return [f"claims=fail (R.claims says {body_names[0]} makes no behaviour claim (none) and lists {len(claims)} for it: keep one)"], False
    if nones:
        return [f"claims=pass none ({_short(nones[0].get('none') or '', 80)})"], True
    bad = []
    for c in claims:
        text, proof = c.get("text") or "", c.get("proof") or ""
        if not _str(text) or _norm(text) not in body:
            bad.append(f"claim_fail=quote not in the body: {_short(text, 80)!r}")
            continue
        path = proof_path(proof)
        if not path or not at_head(path):
            bad.append(f"claim_fail=proof {proof!r} does not exist at head (claim {_short(text, 60)!r})")
        elif path not in changed and not TEST_PATH_RE.search(path):
            bad.append(f"claim_fail=proof {path} is neither a file the branch changed nor a test (claim {_short(text, 60)!r})")
    if bad:
        return [f"claims=fail {len(claims) - len(bad)}/{len(claims)} backed"] + bad, False
    return [f"claims=pass {len(claims)}/{len(claims)} backed"], True
