"""The pass record: `topics/review-record.json`, the one file a phase's review writes and the engine reads.

Pure: nothing here writes anything. It reads the record, a phase's findings files and slice files, and runs read-only
`git`. The engine (`review --verdict pass`, `gate open`, the close's pass step, `pr record`, `check`) and the guard hook
import it; each caller builds the scope (`ranges`) itself, both from the one base rule (`wf_record_git.resolve_base`),
and prints the refusals this returns.

The record. A review (the phase's last, or one in front of a PR sent before it) writes it whole, at each tip; nobody
edits it between:

    heads        {repo: sha}: the product tip the review covered (`host` for a single-repo install)
    rulings      [{file, id, ruling: upheld|rejected, why, outcome, by, words, lines, run}], one per finding of
                 every findings file, the earlier files' carried over:
                 - `why`: needed when rejected;
                 - upheld, its heading tagged exactly `minor`: no `outcome` needed (`drop` may say the operator
                   dropped it, neither fixed nor filed: their words are on the gate or in the pass's note);
                 - upheld, any other tag or none: `outcome: fix`, `by` a done slice of this phase, never its
                   decomposition, and, unless that slice's kind is `fix`, begun since the commit the read saw; or, one
                   the operator leaves, `outcome: decision` on a required gate (their words live on the gate) and
                   `outcome: agenda` with `words: operator: "<their literal words>"` on a waived one; or `outcome:
                   agenda` alone for a problem the base had, in lines the phase did not change. Evidence with no
                   `path:line` a repo holds cannot show that: such a ruling adds `lines: pre-existing`, its `why`
                   naming the run on the base, and without it is held as in changed lines;
                 - `run`: the finding's kept reproduction (below).
    kind         none; an older release's bare read wrote `read`, which `check` still reads and nothing passes on

A `run` is a command run from the phase folder, naming the probe `keep-read` copied to `topics/repro/<findings-file
stem>/`, with `{<repo>}` (a `heads` key, `{host}` on a single-repo install) where that repo's checkout path goes, so it
holds no machine path: `python3 topics/repro/code-read-1a2b3c4/C01.py {host}`. Whoever reruns it fills each `{<repo>}`
(and, where it cannot `cd`, puts the phase folder's path before `topics/`; the probe reads no working folder). It exits
0 when the problem is gone, 1 while it shows, 2 when it cannot run; any other exit reads as 2. Only a ruling `fix` is
rerun, and it must exit 0 once its fix is made; 2 is reported, never a failure. A finding no probe can show (an
instruction gap with no code path) has no `run`, and its `why` says so; a ruling whose behaviour a `shrink:` removed
loses its `run`, and its `why` names that slice. Nothing here reads `run` beyond its type. A read at a head already read
replaces that read whole: its findings file, its `topics/repro/<stem>/` folder and its rulings.

Accepted from older records, taught nowhere: a ruling's `lines: changed`, `class`, `model` and `change`, the outcomes
`drop` (but on a minor) and `out-of-model` where `agenda` alone holds, `by: <P>.REVIEW`, `code_reader` (`files`: [path
or {path, repo, head, full}]; or `skipped`: `operator: "<words>"`), and the unread `surfaces`, `unchanged` and `claims`.

The findings files are every `topics/code-read*.md` of the phase and each ruling's `file`; under a `code_reader`, only
the files it lists (none when skipped), every audit's, `topics/code-read-*-audit.md`, and every cross-review's,
`topics/code-read-*-cross.md`. Each is classified against its own repo and the head it was read at: its `repo`, else
the name in `code-read-<repo>.md`, else the one repo the phase changed; its `head`, else the sha in its file name
(`code-read-<sha7>.md`, also with `-audit` or `-cross`, held exactly as a `head`), else the record's head for that repo.
At an older head the diff runs from the base rule's base at that head (merge-base of the tip's base and that head), so a
read taken before a rebase or a merge of main sees only the phase's own lines. A file
R1 cannot place (a repo with no range here, a head that is no commit there, or one outside the phase's range) is
refused; so is an upheld finding the diff must decide, when its path is a file of more than one repo and its file
names no repo. For `pr record` and the guard, which judge the one repo a branch sends, a file or a finding of another
repo of the host is passed over.

The rules (each refusal is one line naming its rule and the offending item):

    R0  the record exists, is a review's (never kind `read`), and in every repo the phase
        changed its head is the tip, or an ancestor of the tip where the phase's own diff is the tip's (wf_record_own: a
        clean merge of main or a base-in's renumbered release keeps it; a phase commit, a merge commit's own edit or a
        main change inside a non-release hunk's context lines does not); `pr record` and the guard judge a tip that
        is an ancestor of the head (a stack's lower branch) at that head
    R1  every findings file is placed and every finding of it ruled. An upheld one its heading tags `minor` needs
        nothing more, unless it is ruled `fix`. Any other upheld in lines the phase changed (the diff decides; the
        ruling's `lines` only when no evidence path parses or names a file a repo holds) takes the outcomes above, no
        other (for `pr record` and the guard a `decision` on any gate: a draft may open with a question left for the
        operator). A `fix` is by a slice of this phase that is done, no decomposition and, unless its kind is `fix`,
        begun at or after the commit the read saw; by the phase's REVIEW (an older review's wording fix) only when a
        commit from the read to the record's head changed the finding's file
    R2  (`pr record` and the guard: what lets a branch leave this machine) the phase is at its last review, `<P>.REVIEW`
        begun and every other slice done or dropped; or another review slice is done and its `outcome` is the operator's
        accept of exactly the record's heads, `accepted <repo>@<sha>[, <repo>@<sha>]: operator: "<their words>"`: once a
        later review's record is written, each repo in it waits for that accept, one accepted before too. A
        time is never read: a commit made while the accept waited is in no accepted head
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from wf_record_git import (classify, commit_time, file_scope, findings_files, _head_matches, HEX_RE, is_ancestor,
                           own_diff_at, range_at, resolve_path, rev_parse)


RECORD_REL = "topics/review-record.json"
FINDINGS_GLOB = "code-read*.md"  # a phase's findings files when the record names no code_reader
BESIDE_GLOBS = ("code-read-*-audit.md", "code-read-*-cross.md")  # audits, cross-reviews: read whatever code_reader says
KINDS = ("review", "read")
MINOR = "minor"  # the one tag, exact, that needs no fix; anything else is held as a major is
RULINGS = ("upheld", "rejected")
LINES = ("changed", "pre-existing")
OUTCOMES = ("fix", "agenda", "drop", "decision", "out-of-model")
TOP_KEYS = ("kind", "heads", "code_reader", "rulings", "surfaces", "unchanged", "claims")  # the last three: unread
RULING_KEYS = ("file", "id", "ruling", "why", "lines", "outcome", "by", "words", "change", "run", "class", "model")  # change: unread
FILE_KEYS = ("path", "repo", "head", "full")
OPERATOR_WORDS_RE = re.compile(r'operator:\s*".*\S.*"', re.S)
ACCEPTED_RE = re.compile(r"accepted ([^\s@,]+@[0-9a-f]{7,64}(?:, [^\s@,]+@[0-9a-f]{7,64})*): (operator:.*)", re.S)
LAST_REVIEW = ("in_progress", "in_review", "pending", "done")  # `<P>.REVIEW` once begun: a stop on it is not its end
SHA_RE = re.compile(r"[0-9a-f]{7,64}")

FINDING_HEAD_RE = re.compile(r"^###[ \t]+(C\d+)\b(.*)$", re.M)
EVIDENCE_RE = re.compile(r"\*{0,2}Evidence[:.]\*{0,2}")
PATH_LINE_RE = re.compile(r"(?<![\w./-])`?((?:[\w.-]+/)*[\w.-]+\.\w+):(\d+)(?:-(\d+))?")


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
    if "kind" in rec and rec["kind"] not in KINDS:
        out.append(f"kind {rec['kind']!r}: expected review or read")
    heads = rec.get("heads")
    if not isinstance(heads, dict) or not heads:
        out.append("heads: expected {repo: sha}, at least one (host for a single-repo install)")
    else:
        out += [f"heads.{k}: {v!r} is not a commit sha" for k, v in heads.items() if not (isinstance(v, str) and SHA_RE.fullmatch(v))]
    if "code_reader" in rec:
        out += _code_reader_problems(rec["code_reader"])
    items = rec.get("rulings", [])
    if not isinstance(items, list):
        out.append("rulings: expected a list")
        items = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            out.append(f"rulings[{i}]: expected an object")
            continue
        out += [f"rulings[{i}]: unknown key {k!r}" for k in item if k not in RULING_KEYS]
        out += [f"rulings[{i}]: {p}" for p in _ruling_problems(item)]
    return out


def _code_reader_problems(cr) -> list:
    if not isinstance(cr, dict) or len(cr) != 1 or not ({"files", "skipped"} & set(cr)):
        return ['code_reader: expected {"files": [...]} or {"skipped": "operator: \\"<words>\\""}']
    if "skipped" in cr:
        return [] if operator_words(cr["skipped"]) else [f'code_reader.skipped {cr["skipped"]!r}: expected operator: "<their words>"']
    if not isinstance(cr["files"], list):
        return ["code_reader.files: expected a list of findings files (a path, or {path, repo, head})"]
    out = []
    for i, f in enumerate(cr["files"]):
        if not isinstance(f, dict):
            if not _str(f):
                out.append(f"code_reader.files[{i}]: expected a findings file path, or {{path, repo, head}}")
            continue
        out += [f"code_reader.files[{i}]: unknown key {k!r} (expected {', '.join(FILE_KEYS)})" for k in f if k not in FILE_KEYS]
        if not _str(f.get("path")):
            out.append(f"code_reader.files[{i}]: needs path (the findings file)")
        if "repo" in f and not _str(f["repo"]):
            out.append(f"code_reader.files[{i}]: repo: expected the name of the repo it read")
        if "head" in f and not (isinstance(f["head"], str) and SHA_RE.fullmatch(f["head"])):
            out.append(f"code_reader.files[{i}]: head {f['head']!r} is not a commit sha")
        if "full" in f and not _str(f["full"]):
            out.append(f"code_reader.files[{i}]: full: expected the id of the slice whose whole diff it read")
    return out


def _ruling_problems(r: dict) -> list:
    out = []
    if not _str(r.get("file")) or not _str(r.get("id")):
        out.append("needs file and id (the findings file and the finding's Cnn)")
    if r.get("ruling") not in RULINGS:
        out.append(f"ruling {r.get('ruling')!r}: expected upheld or rejected")
    if r.get("ruling") == "rejected" and not _str(r.get("why")):
        out.append("a rejected finding needs why")
    for key, allowed in (("lines", LINES), ("outcome", OUTCOMES)):
        if key in r and r[key] not in allowed:
            out.append(f"{key} {r[key]!r}: expected one of {', '.join(allowed)}")
    for key in ("by", "run", "why", "class", "model"):
        if key in r and r[key] is not None and not isinstance(r[key], str):
            out.append(f"{key}: expected a string")
    if "words" in r and not operator_words(r["words"]):
        out.append(f'words {r["words"]!r}: expected operator: "<their literal words>"')
    return out


# ------------------------------------------------------------------------------------- findings and changed lines


def parse_findings(text: str) -> list:
    """The findings of a code reader's file: `### Cnn · lens · severity · status` headings (one that does not read so
    is a finding with no severity), each with the first `path:line[-line]` after its `Evidence:` / `Evidence.` marker
    (path, start, end; None when none parses)."""
    heads = list(FINDING_HEAD_RE.finditer(text))
    out = []
    for i, m in enumerate(heads):
        parts = [p.strip() for p in m.group(2).split(" · ")]  # the first: what stands before the lens, nothing
        lens, severity, status = parts[1:] if len(parts) == 4 and not parts[0] else ("", "", "")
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
        out.append({"id": m.group(1), "lens": lens, "severity": severity, "status": status,
                    "path": path, "start": start, "end": end})
    return out


def findings_entries(rec, pdir) -> list:
    """The findings files R1 reads, as [{path, repo, head}]: code_reader's list when the record has one (none when
    skipped), then every audit's and cross-review's in `topics/`; else every `topics/code-read*.md`, then each
    ruling's `file`."""
    older = "code_reader" in rec
    listed = findings_files(rec["code_reader"]) if older else []
    topics = Path(pdir) / "topics"
    globs = BESIDE_GLOBS if older else (FINDINGS_GLOB,)
    found = sorted(p for g in globs for p in topics.glob(g)) if topics.is_dir() else []
    paths = [f"topics/{p.name}" for p in found if p.is_file()] + ([] if older else [r["file"] for r in rec.get("rulings") or []])
    known = {e["path"] for e in listed}
    return listed + [{"path": p, "repo": None, "head": None} for p in dict.fromkeys(paths) if p not in known]


# ------------------------------------------------------------------------------------------------- slice files


def phase_slices(pdir: Path) -> list:
    """[{id, kind, status, order, created_at, started_at, outcome}] of the phase's slices, by folder name."""
    out = []
    sroot = Path(pdir) / "slices"
    for sdir in sorted(sroot.iterdir()) if sroot.is_dir() else []:
        try:
            data = json.loads((sdir / "slice.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({k: data.get(k) for k in ("id", "kind", "status", "order", "created_at", "started_at", "outcome")})
    return out


def rework_line(pdir: Path) -> str:
    """The `rework=` line a real `close=done` prints before its feedback= line, whatever `[feedback] at_close` says:
    the phase's fix slices in its slice order (`order`, as wf_ids.slice_dirs), a dropped one left out (it repaired
    nothing), for the notebook's `## Rework` (the pr skill's close.md, Look back)."""
    rows = [s for s in phase_slices(pdir) if s.get("kind") == "fix" and s.get("id") and s.get("status") != "dropped"]
    fixes = [str(s["id"]) for s in sorted(rows, key=lambda s: s["order"] if isinstance(s.get("order"), (int, float)) else 999999)]
    return f"rework={','.join(fixes)} -- tag each in the notebook's ## Rework by the pr skill's close.md (Look back)" \
        if fixes else "rework=none"


# ------------------------------------------------------------------------------------------------------ the rules


def check(rec, *, phase: str, pdir: Path, ranges: list, slices: list, required_gate: bool, draft: bool = False,
          repos=None) -> list:
    """The refusals of `rec` (None: no record) on this phase, one line each; empty: the record holds.

    `ranges`: scope_ranges() of the repos the phase changed. `slices`: phase_slices(). `draft` (`pr record` and the
    guard: what a push and a draft need): `ranges` holds the one repo they send, R0 judges a stack's lower branch at the
    head it was read with (_read_with), R1 takes a `decision` on a waived gate too and, by `repos` ({name: (its folder in
    the host, its checkout)}, every repo of the host), passes over what is another repo's, and R2 is asked."""
    if rec is None:
        return [f"R0: no {RECORD_REL}: the review writes it (kind: review, heads at the tip, every finding ruled)"]
    problems = shape_problems(rec)
    if problems:
        return [f"R0: {RECORD_REL} is malformed: {p}" for p in problems]
    if draft:
        ranges = [_read_with(rec["heads"].get(r["name"]), r) for r in ranges]
    out, moved = _r0(rec, ranges)
    names = {r["name"] for r in ranges}
    others = [{"name": name, "cwd": at, "prefix": folder and folder + "/", "files": [], "head": "HEAD"}
              for name, (folder, at) in (repos or {}).items() if draft and name not in names]
    out += _r1(rec, phase=phase, pdir=pdir, ranges=ranges, slices=slices, required_gate=required_gate, moved=moved, draft=draft,
               others=others)
    return out + _r2(rec["heads"], phase, slices) if draft else out


def _r2(heads: dict, phase: str, slices: list) -> list:
    """R2 for a record's `heads`: the phase's last review, or the operator's accept of those commits."""
    last = next((s for s in slices if s["id"] == f"{phase}.REVIEW"), None)
    others = [s for s in slices if s is not last]
    if last and last["status"] in LAST_REVIEW and all(s["status"] in ("done", "dropped") for s in others):
        return []
    if any(s["kind"] == "review" and s["status"] == "done" and _accepts(s["outcome"], heads) for s in others):
        return []
    commits = ", ".join(f"{name}@{sha[:12]}" for name, sha in heads.items())
    return [f"R2: {phase} is not at its last review, and no done review slice's outcome holds the operator's accept of these "
            f"commits: accepted {commits}: operator: \"<their literal words>\""]


def _accepts(outcome, heads: dict) -> bool:
    """True when a review slice's `outcome` is the operator's words on exactly the commits `heads` names."""
    m = ACCEPTED_RE.fullmatch(outcome.strip()) if isinstance(outcome, str) else None
    if m is None or not operator_words(m.group(2)):
        return False
    items = [item.split("@") for item in m.group(1).split(", ")]
    named = dict(items)
    return len(items) == len(heads) and named.keys() == heads.keys() and all(
        _head_matches(named[k], sha) or _head_matches(sha, named[k]) for k, sha in heads.items())


def _read_with(got, r: dict) -> dict:
    """Range `r` at the record's head `got` for its repo when `r`'s tip is an ancestor of it: a stack's lower branch was
    read with the branch above it, so it is judged there. Else `r`, judged at its own tip."""
    head = rev_parse(got, r["cwd"]) if got else None
    if head is None or head == r["head"] or not is_ancestor(r["cwd"], r["head"], head):
        return r
    return range_at(r, head)[0] or r


def _r0(rec, ranges) -> tuple:
    """(R0's refusals, {repo: the recorded head}) -- the second for each repo whose head is not the tip but holds the
    same own diff (R1 places a findings file naming no head there, never at the tip)."""
    out, moved = [], {}
    if rec.get("kind", "review") != "review":
        out.append(f"R0: {RECORD_REL} is kind {rec['kind']}, a bare read's: run a review slice (review-phase), which writes its own")
    heads = rec.get("heads") or {}
    for r in ranges:
        got = heads.get(r["name"])
        if got is None:
            out.append(f"R0: heads names no {r['name']}: the record covers {', '.join(sorted(heads)) or 'no repo'}, the phase changed {r['name']} at {r['head'][:12]}")
        elif not _head_matches(got, r["head"]):
            at = own_diff_at(r, got)  # only here: a head that differs pays for the merge-base, two diffs and a patch-id
            if at:
                moved[r["name"]] = at
            else:
                out.append(f"R0: heads.{r['name']} is {got[:12]}, the phase's tip is {r['head'][:12]}: the record is for an older commit "
                           f"and the phase's own diff changed since; the review writes its record again at the tip")
    return out, moved


def _reads_other(entry: dict, ranges: list, others: list) -> bool:
    """True when a findings file read one of `others`, not the one repo of `ranges`: by the repo it names (its `repo`, else
    the longest name its file name begins with), else by the one that holds the commit it names."""
    tail = re.sub(r"^code-read-?|\.md$", "", Path(entry["path"]).name)
    known = [r["name"] for r in (*ranges, *others)]
    repo = entry["repo"] or max((n for n in known if f"{tail}-".startswith(f"{n}-")), key=len, default=None)
    if repo is None:
        head = entry["head"] or next((t.lower() for t in tail.split("-") if HEX_RE.fullmatch(t.lower())), None)
        repo = next((r["name"] for r in (*ranges, *others) if head and rev_parse(head, r["cwd"])), None)
    return repo in known and repo != ranges[0]["name"]


def _is_others(f: dict, other: bool, ranges: list, others: list) -> bool:
    """True when finding `f` is of one of `others`, not the one repo of `ranges`: its path is not spelled as that repo's and,
    for a file that read another (`other`), another holds it or neither does; for any other file, another alone does."""
    path = f["path"] or ""
    here, there = (path and resolve_path(path, repos) for repos in (ranges, others))
    if here and ranges[0]["prefix"] and path.startswith(ranges[0]["prefix"]):
        return False
    return bool(there or not here) if other else bool(there and not here)


def _r1(rec, *, phase, pdir, ranges, slices, required_gate, moved, draft, others) -> list:
    out = []
    cr = rec.get("code_reader") or {}
    rulings = rec.get("rulings") or []
    by_key = {}
    for r in rulings:
        by_key.setdefault((r["file"], r["id"]), r)
    known, paths, files = set(), [], findings_entries(rec, pdir)
    tips = {r["name"]: moved.get(r["name"], r["head"]) for r in ranges}  # the record's head per repo, once R0 holds
    headless = {}
    if cr.get("files") == []:
        out.append(f"R1: code_reader lists no findings file: leave code_reader out, and every topics/{FINDINGS_GLOB} is read")
    for entry in files:
        rel = entry["path"]
        fpath = Path(rel) if os.path.isabs(rel) else Path(pdir) / rel
        other = bool(others) and _reads_other(entry, ranges, others)
        try:
            text = fpath.read_text(encoding="utf-8")
        except OSError:
            if other:
                continue
            out.append(f"R1: findings file {rel} is missing: the code reader or the audit writes it, and the record names it as written")
            continue
        findings = parse_findings(text)
        known.update((rel, f["id"]) for f in findings)
        if others:
            findings = [f for f in findings if not _is_others(f, other, ranges, others)]
        if other and not findings:
            continue
        if other:  # an audit names one repo and may find in each: what it found here is read at the record's head
            entry = {"path": rel, "repo": ranges[0]["name"], "head": tips[ranges[0]["name"]]}
        paths.append(rel)
        scope, named, why = file_scope(entry, ranges)
        if not named and len(scope) == 1:
            headless.setdefault(scope[0]["name"], []).append(rel)
            if scope[0]["name"] in moved:  # R0 held by the own diff: the read saw the recorded head's lines
                at, why = range_at(scope[0], moved[scope[0]["name"]])
                scope = [at] if at else []
        if why:
            out.append(f"R1: findings file {rel} cannot be placed: {why}: name the repo it read (repo) and the commit "
                       f"it read (head), a commit of the phase's range, so the diff decides its lines")
        unruled = [f["id"] for f in findings if (rel, f["id"]) not in by_key]
        if unruled:
            out.append(f"R1: {rel}: {', '.join(unruled)} unruled: rule every finding (upheld or rejected with why)")
        for f in findings:
            r = by_key.get((rel, f["id"]))
            if r is not None:
                out += _r1_finding(f, r, rel, phase=phase, ranges=scope, placed=not why, slices=slices,
                                   required_gate=required_gate, draft=draft, tips=tips)
    for repo, rels in headless.items():
        if len(rels) > 1:
            out.append(f"R1: {', '.join(rels)} are findings files of {repo} that name no head: write each as "
                       f'{{"path": ..., "repo": "{repo}", "head": "<the commit it read>"}}, so each finding is classified '
                       f"against the lines that read saw")
    for r in rulings:
        if (r["file"], r["id"]) not in known and r["file"] in paths and Path(pdir, r["file"]).is_file():
            out.append(f"R1: the ruling for {r['id']} names no finding in {r['file']}")
    return out


def _r1_finding(f, r, rel, *, phase, ranges, placed, slices, required_gate, draft, tips) -> list:
    """R1 for one ruled finding. A finding of a file that is not `placed` (refused once, by _r1) gets only its outcome
    and `by` checks: no line rule runs on a file the diff cannot place. `tips`: the record's head per repo, where an older
    review's own fix must show; `draft`: an open `decision` holds on a waived gate too."""
    outcome = r.get("outcome")
    if r["ruling"] == "rejected" or (f["severity"] == MINOR and outcome != "fix"):
        return []
    name = f"{f['id']} ({rel})"
    if outcome is None:
        return [f"R1: {name} is upheld with no outcome, its heading tagged {f['severity'] or 'nothing readable'}: fix, agenda "
                f"or decision (only one tagged {MINOR} needs none)"]
    if outcome == "fix":
        return _fix_by(f, r, name, phase, slices, ranges if placed else [], tips)
    # The operator filed it (shape_problems held the words' form), on a waived gate only: a required gate keeps its one
    # store of the operator's word, the gate's acceptance.words, so a ruling's words never stand in for them there.
    filed = outcome == "agenda" and "words" in r and not required_gate
    if not placed or filed or (outcome == "decision" and (required_gate or draft)):
        return []  # the lines decide nothing here
    lines, where = classify(f, ranges)
    said, fix = r.get("lines"), "fix it in this round (outcome fix, by a done slice of this phase)"
    if lines == "ambiguous":
        return [f"R1: {name} is upheld and ruled {outcome}, but {where} and {rel} names no repo: write it as "
                f'{{"path": "{rel}", "repo": "<the repo it read>", "head": "<the commit it read>"}}, so the diff decides its lines']
    if lines is None:
        lines = said or "changed"
        where = f"{where}; the ruling's lines: {said or 'none, so changed'}"
        if said is None:
            fix += ", or, for a problem the base had, say so (outcome agenda, lines: pre-existing, why naming the run on the base)"
    if lines != "changed":
        return []
    filing = ', or file it on the agenda with the operator\'s words (outcome agenda, words: operator: "<their literal words>")'
    if outcome == "decision":
        return [f"R1: {name} is upheld in lines the phase changed, {where}, and ruled decision, but the gate is not required: {fix}{filing}"]
    note = " (the ruling says pre-existing; the diff decides)" if said == "pre-existing" and "added hunk" in where else ""
    alt = ", or, on this required gate, a decision for the walkthrough (the operator's call)" if required_gate else filing
    words = ("" if "words" not in r else " with words, which file a finding only on a waived gate (a required gate "
             "keeps the operator's words on the gate)" if required_gate else " with words, which file only an agenda outcome")
    return [f"R1: {name} is upheld in lines the phase changed, {where}{note}, and ruled {outcome}{words}: {fix}{alt}"]


def _fix_by(f, r, name, phase, slices, scope, tips) -> list:
    """A fix ruling's `by`: a done slice of this phase, never its decomposition (it changes no product), nor one whose
    work began before the commit the read saw (it may be the cause; a `fix` slice is cut for a finding, so its time is
    not read); its REVIEW (any status: the pass drives it done) only as `_review_fix_why` allows."""
    by = r.get("by")
    if not _str(by):
        return [f"R1: {name} is ruled fix with no by: name the slice of this phase that fixed it"]
    s = next((s for s in slices if s.get("id") == by), None)
    if s is None:
        return [f"R1: {name} is ruled fix by {by}, which is no slice of {phase}"]
    if s.get("kind") == "review":
        why = _review_fix_why(f, scope, tips)
        return [f"R1: {name} is ruled fix by {by}, but {why}: name the done slice that fixed it"] if why else []
    if s.get("kind") == "decomposition":
        return [f"R1: {name} is ruled fix by {by}, a decomposition slice, which changes no product: name the done slice that fixed it"]
    if s.get("status") != "done":
        return [f"R1: {name} is ruled fix by {by}, which is {s.get('status')}, not done"]
    if s.get("kind") != "fix":
        saw = next((r["head"][:12] for r in scope if _began(s) < commit_time(r["cwd"], r["head"])), None)
        if saw:
            return [f"R1: {name} is ruled fix by {by}, which began before the commit this read saw ({saw}), so it cannot "
                    f"have fixed what that read found: name the done slice that fixed it since"]
    return []


def _began(s) -> float:
    """When slice `s`'s work began, in epoch seconds (made done with no start: when it was made); 0 when neither reads."""
    try:
        return datetime.fromisoformat(str(s.get("started_at") or s.get("created_at")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _review_fix_why(f, scope, tips):
    """None when a commit after the read changed the finding's file (what an older review's wording fix, made in place,
    leaves in git), else why not (fail closed): a first-parent non-merge commit from the findings file's head (`scope`'s)
    to the record's head (`tips`)."""
    hit = resolve_path(f["path"], scope) if f.get("path") and scope else None
    if hit is None or hit[0] == "ambiguous":
        return "its evidence names no one file of the phase's repos"
    rng, rel, _how = hit
    cwd = rng["cwd"]
    read, tip = rev_parse(rng["head"], cwd), rev_parse(tips.get(rng["name"]) or "", cwd)
    if read is None or tip is None or not is_ancestor(cwd, read, tip):
        return f"the read's head is no ancestor of the record's head in {rng['name']}"
    try:
        proc = subprocess.run(["git", "rev-list", "-1", "--first-parent", "--no-merges", f"{read}..{tip}", "--", f":(literal){rel}"],
                              cwd=str(cwd), capture_output=True, text=True, errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return f"git cannot list the commits {read[:12]}..{tip[:12]} in {rng['name']}"
    return None if proc.returncode == 0 and proc.stdout.strip() else f"no commit after the read ({read[:12]}) up to the record's head ({tip[:12]}) changes {rng['prefix']}{rel}"
